# Plays the Typing SFX sounds without holding up NVDA.

import contextlib
import ctypes
import threading
import wave

import config
import nvwave
from logHandler import log

# The start of a sound is sent in one piece that fits in the audio buffer. With shorter pieces the
# buffer can run empty while NVDA is busy, and a broken-up sound is heard as a quieter one.
FIRST_CHUNK_MS = 200
# The rest is sent in shorter pieces, so that a new key press doesn't wait for a long sound to end.
CHUNK_MS = 50


def _canKeepPlayersOpen():
	"""The background player needs the audio system that NVDA 2025.1 and later have."""
	try:
		config.conf["audio"]["outputDevice"]
	except KeyError:
		return False
	return hasattr(nvwave, "AudioPurpose")


class SoundPlayer(threading.Thread):
	"""Plays one sound at a time in the background. A new sound replaces the current one.

	nvwave.playWaveFile opens a new audio stream for every sound, and does it on NVDA's main thread,
	so NVDA can't speak or react to keys until the audio device answers. Here the streams stay open
	between sounds, and only this thread ever waits for the audio device.
	"""

	def __init__(self):
		super().__init__(name="TypingSFXAudio", daemon=True)
		self._condition = threading.Condition()
		self._request = None
		self._stopping = False
		# Only this thread uses the attributes below.
		self._clips = {}
		self._players = {}
		self._playersDevice = None
		self._currentPlayer = None

	def play(self, path):
		request = (path, config.conf["audio"]["outputDevice"])
		with self._condition:
			self._request = request
			self._condition.notify()

	def terminate(self):
		with self._condition:
			self._stopping = True
			self._condition.notify()
		self.join(timeout=2)

	def run(self):
		# The audio system needs COM on the thread that opens a stream.
		ctypes.windll.ole32.CoInitializeEx(None, 0)
		try:
			while True:
				with self._condition:
					while self._request is None and not self._stopping:
						self._condition.wait()
					if self._stopping:
						break
					path, outputDevice = self._request
					self._request = None
				self._playSafely(path, outputDevice)
			if self._currentPlayer is not None:
				self._currentPlayer.stop()
		except Exception:
			log.exception("Typing SFX: the sound player stopped working")
		finally:
			self._closePlayers()
			ctypes.windll.ole32.CoUninitialize()

	def _playSafely(self, path, outputDevice):
		try:
			clip = self._loadClip(path)
		except Exception:
			log.exception("Typing SFX: could not read %s" % path)
			return
		try:
			self._playClip(clip, outputDevice)
		except Exception:
			# The audio device may have been removed or reset. Try once with a new stream.
			log.debugWarning("Typing SFX: reopening the audio device", exc_info=True)
			self._closePlayers()
			try:
				self._playClip(clip, outputDevice)
			except Exception:
				log.debugWarning("Typing SFX: could not play %s" % path, exc_info=True)
				self._closePlayers()

	def _closePlayers(self):
		self._currentPlayer = None
		self._players.clear()

	def _loadClip(self, path):
		"""Returns the format and the audio data of a wave file. Each file is read from disk once."""
		clip = self._clips.get(path)
		if clip is None:
			with contextlib.closing(wave.open(path, "rb")) as f:
				audioFormat = (f.getnchannels(), f.getframerate(), f.getsampwidth())
				clip = (audioFormat, f.readframes(f.getnframes()))
			self._clips[path] = clip
		return clip

	def _getPlayer(self, audioFormat, outputDevice):
		if outputDevice != self._playersDevice:
			self._closePlayers()
			self._playersDevice = outputDevice
		player = self._players.get(audioFormat)
		if player is None:
			channels, sampleRate, sampleWidth = audioFormat
			player = nvwave.WavePlayer(
				channels=channels,
				samplesPerSec=sampleRate,
				bitsPerSample=sampleWidth * 8,
				outputDevice=outputDevice,
				wantDucking=False,
				purpose=nvwave.AudioPurpose.SOUNDS,
			)
			self._players[audioFormat] = player
		return player

	def _playClip(self, clip, outputDevice):
		audioFormat, data = clip
		player = self._getPlayer(audioFormat, outputDevice)
		if self._currentPlayer is not None and self._currentPlayer is not player:
			self._currentPlayer.stop()
		self._currentPlayer = player
		player.stop()
		channels, sampleRate, sampleWidth = audioFormat
		frameSize = channels * sampleWidth
		start = 0
		end = sampleRate * FIRST_CHUNK_MS // 1000 * frameSize
		while start < len(data):
			player.feed(data[start:end])
			if self._request is not None or self._stopping:
				return
			start = end
			end += sampleRate * CHUNK_MS // 1000 * frameSize


_player = None


def initialize():
	global _player
	if _player is None and _canKeepPlayersOpen():
		_player = SoundPlayer()
		_player.start()


def terminate():
	global _player
	if _player is not None:
		_player.terminate()
		_player = None


def play(path):
	"""Plays a wave file and returns at once."""
	if _player is None or not _player.is_alive():
		nvwave.playWaveFile(path, True)
		return
	# NVDA Remote and other add-ons use this to send sounds elsewhere or to silence them.
	if nvwave.decide_playWaveFile.decide(
		fileName=path, asynchronous=True, isSpeechWaveFileCommand=False
	):
		_player.play(path)
