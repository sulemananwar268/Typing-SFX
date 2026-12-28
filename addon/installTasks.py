# -*- coding: UTF-8 -*-

# Install tasks for the Typing SFX NVDA add-on.
# Covered by the GNU General Public License.

import addonHandler

# The add-on's name up to version 2.3. The Add-on Store does not allow spaces in names.
OLD_ADDON_NAME = "Typing SFX"


def onInstall():
	"""Removes the add-on installed under its old name, which NVDA sees as a different add-on.
	Settings and profiles are stored outside the add-on, so they are kept.
	"""
	# Removing an add-on can change NVDA's collection of add-ons, so go through a copy.
	for addon in list(addonHandler.getAvailableAddons()):
		if addon.name == OLD_ADDON_NAME and not addon.isPendingRemove:
			addon.requestRemove()
