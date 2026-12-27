# -*- coding: UTF-8 -*-

# GitHub Releases auto-updater for the Typing SFX NVDA add-on.
# Covered by the GNU General Public License.

import hashlib
import html
import json
import os
import re
import ssl
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

import addonHandler
import config
import core
import globalVars
import gui
import wx
from addonHandler import addonVersionCheck
from logHandler import log

addonHandler.initTranslation()

GITHUB_REPO = "sulemananwar268/Typing-SFX"
GITHUB_LATEST_RELEASE_API = "https://api.github.com/repos/%s/releases/latest" % GITHUB_REPO
GITHUB_RELEASES_URL = "https://github.com/%s/releases" % GITHUB_REPO

ADDON_NAME = "Typing SFX"
DISPLAY_NAME = "Typing SFX"
USER_AGENT_NAME = "Typing-SFX-NVDA-AddOn"

CONFIG_SECTION = "TypingSFXUpdater"
STARTUP_DELAY_MS = 8000

_checkLock = threading.Lock()
_checkInProgress = False
# True from the moment the update dialog opens until any download it started has finished.
_updateInProgress = False
# Version installed by this updater that is waiting for NVDA to restart.
_pendingRestartVersion = None


def _getSetting(key, default):
	# Update settings always live in NVDA's base configuration. Going through config.conf[...]
	# would store them in whichever configuration profile happens to be active, so a version
	# skipped while an application profile is active would be offered again at the next start.
	try:
		return config.conf.profiles[0][CONFIG_SECTION][key]
	except KeyError:
		return default


def _setSetting(key, value):
	baseProfile = config.conf.profiles[0]
	if CONFIG_SECTION not in baseProfile:
		baseProfile[CONFIG_SECTION] = {}
	baseProfile[CONFIG_SECTION][key] = value


def isAutoCheckEnabled():
	"""Returns True if updates should be checked for when NVDA starts."""
	# Values loaded from nvda.ini are strings, since this section has no config spec.
	return str(_getSetting("autoCheckUpdates", True)).lower() != "false"


def setAutoCheckEnabled(enabled):
	_setSetting("autoCheckUpdates", bool(enabled))


def getCurrentVersion():
	"""Returns the installed add-on version string."""
	try:
		version = addonHandler.getCodeAddon().manifest.get("version")
		if version:
			return str(version).strip()
	except Exception:
		log.debugWarning("Could not get the add-on version from NVDA", exc_info=True)
	# Fallback: read manifest.ini from the add-on's root folder.
	try:
		rootDir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
		with open(os.path.join(rootDir, "manifest.ini"), "r", encoding="utf-8") as f:
			for line in f:
				match = re.match(r"^\s*version\s*=\s*(.+?)\s*$", line)
				if match:
					return match.group(1).strip("\"'")
	except Exception:
		log.debugWarning("Could not read the add-on version from manifest.ini", exc_info=True)
	return "0.0.0"


def normalizeVersionString(versionStr):
	"""Strips whitespace and a leading 'V', 'V-' or 'V.' from a version or tag string."""
	return re.sub(r"^[vV][-_. ]?(?=\d)", "", (versionStr or "").strip())


def parseVersion(versionStr):
	"""Parses a version string such as 'V-2.1' into a tuple of ints, without trailing zeros."""
	numbers = [int(n) for n in re.findall(r"\d+", normalizeVersionString(versionStr))]
	while numbers and numbers[-1] == 0:
		numbers.pop()
	return tuple(numbers)


def isNewerVersion(latestStr, currentStr):
	"""Returns True if latestStr is a strictly newer version than currentStr."""
	return parseVersion(latestStr) > parseVersion(currentStr)


def _openUrl(url, currentVersion, timeout, accept=None):
	headers = {"User-Agent": "%s/%s" % (USER_AGENT_NAME, currentVersion)}
	if accept:
		headers["Accept"] = accept
	request = urllib.request.Request(url, headers=headers)
	return urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context())


def _fetchLatestReleaseFromWebsite(currentVersion):
	"""Gets the latest release from github.com pages, which don't count towards the API rate limit.
	GitHub allows 60 anonymous API requests an hour for each public IP address. Many people can share
	one address, so the limit is easily reached. Returns the same details as fetchLatestRelease.
	"""
	with _openUrl(GITHUB_RELEASES_URL + "/latest", currentVersion, timeout=15) as response:
		# GitHub redirects to /releases/tag/<tag>, or to /releases if nothing is published.
		htmlUrl = response.geturl()
	_base, separator, tagInUrl = htmlUrl.partition("/releases/tag/")
	version = normalizeVersionString(urllib.parse.unquote(tagInUrl))
	if not separator or not version:
		return None

	releaseInfo = {
		"version": version,
		"notes": "",
		"htmlUrl": htmlUrl,
		"downloadUrl": "",
		"size": 0,
		"digest": "",
	}
	# The version alone is enough to tell the user about an update. Without the package address,
	# the update dialog offers the release page instead of installing the update.
	try:
		page = _readText("%s/expanded_assets/%s" % (GITHUB_RELEASES_URL, tagInUrl), currentVersion)
		releaseInfo["downloadUrl"], releaseInfo["digest"] = _parseAssets(page)
	except Exception:
		log.debugWarning("Could not get the release package from github.com", exc_info=True)
	try:
		feed = _readText(GITHUB_RELEASES_URL + ".atom", currentVersion)
		releaseInfo["notes"] = _parseNotes(feed, tagInUrl)
	except Exception:
		log.debugWarning("Could not get the release notes from github.com", exc_info=True)
	return releaseInfo


def _readText(url, currentVersion):
	with _openUrl(url, currentVersion, timeout=15) as response:
		return response.read().decode("utf-8", errors="replace")


def _parseAssets(page):
	"""Finds the add-on package in GitHub's list of release files. Returns its address and digest."""
	match = re.search(r'href="(/[^"]+/releases/download/[^"]+\.nvda-addon)"', page, re.IGNORECASE)
	if not match:
		return "", ""
	# The digest comes after the link, before the link to the next file.
	digest = re.search(r"sha256:[0-9a-f]{64}", page[match.end():].partition("href=")[0])
	url = "https://github.com" + html.unescape(match.group(1))
	return url, digest.group(0) if digest else ""


def _parseNotes(feed, tagInUrl):
	"""Finds the notes of a release in the releases feed and returns them as plain text."""
	for entry in feed.split("<entry>")[1:]:
		if '/releases/tag/%s"' % tagInUrl not in entry:
			continue
		match = re.search(r"<content[^>]*>(.*?)</content>", entry, re.DOTALL)
		if not match:
			break
		# The feed holds escaped HTML.
		text = html.unescape(match.group(1))
		text = re.sub(r"<li[^>]*>\s*", "- ", text)
		text = re.sub(r"<br[^>]*>\n?", "\n", text)
		text = html.unescape(re.sub(r"<[^>]+>", "", text))
		text = re.sub(r"\n\s*\n", "\n", text).strip()
		return "" if text == "No content." else text
	return ""


def fetchLatestRelease(currentVersion):
	"""Returns details of the latest GitHub release, or None if nothing is published."""
	try:
		with _openUrl(
			GITHUB_LATEST_RELEASE_API,
			currentVersion,
			timeout=15,
			accept="application/vnd.github+json",
		) as response:
			data = json.loads(response.read().decode("utf-8", errors="replace"))
	except urllib.error.HTTPError as e:
		if e.code == 404:
			# The repository has no published releases yet.
			return None
		# Most often 403 or 429, because the API rate limit has been reached.
		log.debugWarning("GitHub API request failed (%s), using github.com instead" % e)
		return _fetchLatestReleaseFromWebsite(currentVersion)

	if data.get("draft") or data.get("prerelease"):
		return None
	version = normalizeVersionString(data.get("tag_name"))
	if not version:
		return None

	releaseInfo = {
		"version": version,
		"notes": (data.get("body") or "").strip(),
		"htmlUrl": data.get("html_url") or GITHUB_RELEASES_URL,
		"downloadUrl": "",
		"size": 0,
		"digest": "",
	}
	for asset in data.get("assets") or []:
		url = asset.get("browser_download_url")
		if url and (asset.get("name") or "").lower().endswith(".nvda-addon"):
			releaseInfo["downloadUrl"] = url
			releaseInfo["size"] = int(asset.get("size") or 0)
			releaseInfo["digest"] = asset.get("digest") or ""
			break
	return releaseInfo


class UpdateAvailableDialog(wx.Dialog):
	"""Tells the user about a newer release and lets them choose what to do."""

	def __init__(self, parent, currentVersion, releaseInfo):
		super().__init__(
			parent,
			# Translators: Title of the dialog shown when an add-on update is available.
			title=_("{name} Add-on Update Available").format(name=DISPLAY_NAME),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
		)
		self.releaseInfo = releaseInfo
		mainSizer = wx.BoxSizer(wx.VERTICAL)

		introLabel = wx.StaticText(
			self,
			# Translators: Main message of the dialog shown when an add-on update is available.
			label=_(
				"A new version of the {name} add-on is available.\n\n"
				"Installed version: {current}\n"
				"Latest version: {latest}"
			).format(name=DISPLAY_NAME, current=currentVersion, latest=releaseInfo["version"]),
		)
		introLabel.Wrap(460)
		mainSizer.Add(introLabel, flag=wx.ALL | wx.EXPAND, border=12)

		# Translators: Label of the release notes text box.
		notesLabel = wx.StaticText(self, label=_("What's new:"))
		mainSizer.Add(notesLabel, flag=wx.LEFT | wx.RIGHT | wx.TOP, border=12)
		self.notesCtrl = wx.TextCtrl(
			self,
			# Translators: Shown when a release has no release notes.
			value=releaseInfo["notes"] or _("No release notes provided."),
			style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP,
			size=(480, 180),
		)
		mainSizer.Add(self.notesCtrl, proportion=1, flag=wx.ALL | wx.EXPAND, border=12)

		buttonSizer = wx.BoxSizer(wx.HORIZONTAL)
		defaultButton = None
		if releaseInfo["downloadUrl"]:
			# Translators: Button that downloads and installs the new add-on version.
			defaultButton = updateButton = wx.Button(self, wx.ID_YES, label=_("&Update Now"))
			updateButton.Bind(wx.EVT_BUTTON, lambda evt: self.EndModal(wx.ID_YES))
			buttonSizer.Add(updateButton, flag=wx.RIGHT, border=6)

		# Translators: Button that opens the GitHub release page in a web browser.
		openPageButton = wx.Button(self, label=_("&Open Release Page"))
		openPageButton.Bind(wx.EVT_BUTTON, self.onOpenPage)
		buttonSizer.Add(openPageButton, flag=wx.RIGHT, border=6)

		# Translators: Button that stops automatic notifications about this version.
		skipButton = wx.Button(self, label=_("&Skip This Version"))
		skipButton.Bind(wx.EVT_BUTTON, self.onSkipVersion)
		buttonSizer.Add(skipButton, flag=wx.RIGHT, border=6)

		# Translators: Button that closes the update dialog until the next check.
		laterButton = wx.Button(self, wx.ID_CANCEL, label=_("Remind Me &Later"))
		buttonSizer.Add(laterButton)
		mainSizer.Add(buttonSizer, flag=wx.ALL | wx.ALIGN_RIGHT, border=12)

		self.SetSizerAndFit(mainSizer)
		self.CentreOnScreen()
		defaultButton = defaultButton or openPageButton
		defaultButton.SetDefault()
		defaultButton.SetFocus()

	def onOpenPage(self, evt):
		os.startfile(self.releaseInfo["htmlUrl"])
		self.EndModal(wx.ID_CANCEL)

	def onSkipVersion(self, evt):
		_setSetting("skippedVersion", self.releaseInfo["version"])
		self.EndModal(wx.ID_CANCEL)


def _showMessage(message, style=wx.OK | wx.ICON_INFORMATION):
	# Translators: Title of messages about add-on updates.
	return gui.messageBox(message, _("{name} Add-on Updates").format(name=DISPLAY_NAME), style)


def _showUpdateDialog(currentVersion, releaseInfo):
	global _updateInProgress
	if _updateInProgress:
		return
	_updateInProgress = True
	downloadStarted = False
	try:
		gui.mainFrame.prePopup()
		try:
			dialog = UpdateAvailableDialog(gui.mainFrame, currentVersion, releaseInfo)
			try:
				choice = dialog.ShowModal()
			finally:
				dialog.Destroy()
		finally:
			gui.mainFrame.postPopup()
		if choice == wx.ID_YES:
			_startDownload(currentVersion, releaseInfo)
			downloadStarted = True
	finally:
		if not downloadStarted:
			_updateInProgress = False


class _Download:
	"""Downloads the add-on package in a background thread. The main thread polls its state."""

	def __init__(self, currentVersion, releaseInfo):
		self.currentVersion = currentVersion
		self.releaseInfo = releaseInfo
		self.cancelled = threading.Event()
		self.finished = threading.Event()
		self.percent = 0
		self.path = None
		self.error = None
		threading.Thread(target=self._run, name="%sDownload" % CONFIG_SECTION, daemon=True).start()

	def _run(self):
		try:
			self._fetch()
		except Exception as e:
			log.error("%s: update download failed" % DISPLAY_NAME, exc_info=True)
			self.error = str(e) or type(e).__name__
		if self.cancelled.is_set():
			# The main thread stopped waiting, so nothing else will clean up.
			self.removeFile()
		self.finished.set()

	def _fetch(self):
		handle, self.path = tempfile.mkstemp(prefix="nvda_addon_update_", suffix=".nvda-addon")
		size = self.releaseInfo["size"]
		sha256 = hashlib.sha256()
		downloaded = 0
		with os.fdopen(handle, "wb") as outFile:
			with _openUrl(self.releaseInfo["downloadUrl"], self.currentVersion, timeout=60) as response:
				while not self.cancelled.is_set():
					chunk = response.read(65536)
					if not chunk:
						break
					outFile.write(chunk)
					sha256.update(chunk)
					downloaded += len(chunk)
					if size:
						self.percent = min(99, downloaded * 100 // size)
		if self.cancelled.is_set():
			return
		if size and downloaded != size:
			raise ValueError("The download is incomplete")
		algorithm, _sep, expectedHash = self.releaseInfo["digest"].partition(":")
		if algorithm == "sha256" and sha256.hexdigest() != expectedHash.lower():
			raise ValueError("The downloaded file is corrupted")

	def removeFile(self):
		if self.path and os.path.exists(self.path):
			try:
				os.remove(self.path)
			except OSError:
				log.debugWarning("Could not remove %s" % self.path, exc_info=True)


def _startDownload(currentVersion, releaseInfo):
	"""Downloads and then installs the add-on package, showing a progress dialog."""
	gui.mainFrame.prePopup()
	try:
		progressDialog = wx.ProgressDialog(
			# Translators: Title of the progress dialog shown while downloading an update.
			_("Downloading {name} Add-on").format(name=DISPLAY_NAME),
			# Translators: Message of the progress dialog shown while downloading an update.
			_("Downloading version {version}...").format(version=releaseInfo["version"]),
			maximum=100,
			parent=gui.mainFrame,
			style=wx.PD_APP_MODAL | wx.PD_CAN_ABORT,
		)
	except Exception:
		gui.mainFrame.postPopup()
		raise
	_pollDownload(_Download(currentVersion, releaseInfo), progressDialog)


def _pollDownload(download, progressDialog):
	global _updateInProgress
	if not download.finished.is_set():
		if progressDialog.Update(download.percent)[0]:
			wx.CallLater(100, _pollDownload, download, progressDialog)
			return
		download.cancelled.set()
	progressDialog.Destroy()
	gui.mainFrame.postPopup()
	try:
		if download.cancelled.is_set():
			if download.finished.is_set():
				download.removeFile()
			return
		try:
			if download.error:
				_reportDownloadError(download)
			else:
				_installAndOfferRestart(download.releaseInfo, download.path)
		finally:
			download.removeFile()
	finally:
		_updateInProgress = False


def _reportDownloadError(download):
	answer = _showMessage(
		# Translators: Shown when downloading an add-on update fails.
		_(
			"Could not download the {name} add-on update.\n\n"
			"Error: {error}\n\n"
			"Would you like to open the release page in your browser instead?"
		).format(name=DISPLAY_NAME, error=download.error),
		wx.YES_NO | wx.ICON_ERROR,
	)
	if answer == wx.YES:
		os.startfile(download.releaseInfo["htmlUrl"])


def _installAndOfferRestart(releaseInfo, path):
	global _pendingRestartVersion
	try:
		_installBundle(path)
	except Exception as e:
		log.error("%s: update installation failed" % DISPLAY_NAME, exc_info=True)
		_showMessage(
			# Translators: Shown when installing a downloaded add-on update fails.
			_("Failed to install the downloaded update.\n\nError: {error}").format(error=e),
			wx.OK | wx.ICON_ERROR,
		)
		return
	_pendingRestartVersion = releaseInfo["version"]
	_setSetting("skippedVersion", "")
	_offerRestart()


def _installBundle(path):
	"""Installs the add-on package at path in place of the installed version."""
	bundle = addonHandler.AddonBundle(path)
	if bundle.manifest["name"].lower() != ADDON_NAME.lower():
		raise ValueError("Unexpected add-on in the package: %s" % bundle.manifest["name"])
	if not addonVersionCheck.isAddonCompatible(bundle) and not getattr(
		bundle, "overrideIncompatibility", False
	):
		# NVDA would disable the new version after restarting, leaving the user without the add-on.
		# Translators: Shown when an add-on update does not support the running version of NVDA.
		raise ValueError(_("This update is not compatible with your version of NVDA."))

	previousAddons = [
		addon
		for addon in addonHandler.getAvailableAddons()
		if addon.name.lower() == ADDON_NAME.lower() and not addon.isPendingRemove
	]
	addonHandler.installAddonBundle(bundle)
	# Recent NVDA versions record installation errors on the bundle instead of raising them.
	installErrors = getattr(bundle, "_installExceptions", None)
	if installErrors:
		raise installErrors[0]
	# Only now is it safe to remove the old version: if the installation failed, it stays.
	for addon in previousAddons:
		addon.requestRemove()


def _offerRestart():
	answer = _showMessage(
		# Translators: Asks to restart NVDA after an add-on update was installed.
		_(
			"{name} add-on version {version} has been installed.\n\n"
			"NVDA must restart for the update to take effect. Would you like to restart NVDA now?"
		).format(name=DISPLAY_NAME, version=_pendingRestartVersion),
		wx.YES_NO | wx.ICON_INFORMATION,
	)
	if answer == wx.YES:
		core.restart()


def checkForUpdates(manual=False):
	"""Checks GitHub for a newer release in a background thread. Call this on the main thread.
	Automatic checks only ever show the update dialog. Manual checks always report a result,
	and offer a version even if it was skipped.
	"""
	global _checkInProgress
	if globalVars.appArgs.secure:
		return
	if not manual and not isAutoCheckEnabled():
		return
	if _pendingRestartVersion:
		if manual:
			wx.CallAfter(_offerRestart)
		return
	with _checkLock:
		alreadyRunning = _checkInProgress or _updateInProgress
		if not alreadyRunning:
			_checkInProgress = True
	if alreadyRunning:
		if manual:
			# Translators: Shown when an update check or download is already running.
			wx.CallAfter(_showMessage, _("An update check or download is already in progress."))
		return

	threading.Thread(
		target=_checkWorker,
		args=(manual, getCurrentVersion(), str(_getSetting("skippedVersion", ""))),
		name="%sCheck" % CONFIG_SECTION,
		daemon=True,
	).start()


def _checkWorker(manual, currentVersion, skippedVersion):
	global _checkInProgress
	try:
		releaseInfo = fetchLatestRelease(currentVersion)
		if releaseInfo is None:
			if manual:
				wx.CallAfter(
					_showMessage,
					# Translators: Shown when there are no releases on GitHub.
					_("No releases are published yet. You are using version {version}.").format(
						version=currentVersion
					),
				)
		elif not isNewerVersion(releaseInfo["version"], currentVersion):
			if manual:
				wx.CallAfter(
					_showMessage,
					# Translators: Shown when the add-on is up to date.
					_("You are already using the latest version of the {name} add-on ({version}).").format(
						name=DISPLAY_NAME, version=currentVersion
					),
				)
		elif manual or releaseInfo["version"] != skippedVersion:
			wx.CallAfter(_showUpdateDialog, currentVersion, releaseInfo)
	except Exception as e:
		log.warning("%s: update check failed: %s" % (DISPLAY_NAME, e))
		if manual:
			wx.CallAfter(
				_showMessage,
				# Translators: Shown when an update check fails.
				_("Could not check for updates right now.\n\nError: {error}").format(error=e),
				wx.OK | wx.ICON_ERROR,
			)
	finally:
		with _checkLock:
			_checkInProgress = False


def scheduleStartupCheck():
	"""Schedules the automatic check. Returns the timer, or None if no check is needed."""
	if globalVars.appArgs.secure or not isAutoCheckEnabled():
		return None
	return wx.CallLater(STARTUP_DELAY_MS, checkForUpdates)
