# TinyTuya Module
# -*- coding: utf-8 -*-
#
# Trimmed copy of tinytuya 1.22.1 tinytuya/core/crypto_helper.py (MIT, see LICENSE).
# Changes from the original, listed in VENDORED.md:
#   1. Only pyca/cryptography is used (Home Assistant ships it). The fallbacks to
#      PyCryptodome, PyCrypto and pyaes are removed.
#   2. get_encryption_iv() always draws a random GCM nonce. The original used the
#      fixed nonce b'0123456789ab' whenever debug logging was on, which reuses the
#      nonce under one session key.

import base64
import logging
import os

from cryptography import __version__ as Crypto_version
from cryptography.hazmat.primitives.ciphers import Cipher as Crypto
from cryptography.hazmat.primitives.ciphers import modes as Crypto_modes
from cryptography.hazmat.primitives.ciphers.algorithms import AES

log = logging.getLogger(__name__)


# Cryptography Helpers
class _AESCipher_Base(object):
    def __init__(self, key):
        self.key = key

    @classmethod
    def get_encryption_iv( cls, iv ):
        if not cls.CRYPTOLIB_HAS_GCM:
            raise NotImplementedError( 'Crypto library does not support GCM' )
        if iv is True:
            # GCM nonce: must be unique per (key, message).  A time-derived
            # or constant nonce reuses the value across messages under the
            # same session key, which breaks GCM confidentiality and allows
            # tag forgery.  The IV is transmitted in the frame, so a random
            # value is fully wire-compatible.
            iv = os.urandom(12)
        return iv

    @classmethod
    def get_decryption_iv( cls, iv, data ):
        if not cls.CRYPTOLIB_HAS_GCM:
            raise NotImplementedError( 'Crypto library does not support GCM' )
        if iv is True:
            iv = data[:12]
            data = data[12:]
        return iv, data

    @staticmethod
    def _pad(s, bs):
        padnum = bs - len(s) % bs
        return s + padnum * chr(padnum).encode()

    @staticmethod
    def _unpad(s, verify_padding=False):
        padlen = ord(s[-1:])
        if padlen < 1 or padlen > 16:
            raise ValueError("invalid padding length byte")
        if verify_padding and s[-padlen:] != (padlen * chr(padlen).encode()):
            raise ValueError("invalid padding data")
        return s[:-padlen]

class _AESCipher_pyca(_AESCipher_Base):
    def encrypt(self, raw, use_base64=True, pad=True, iv=False, header=None): # pylint: disable=W0621
        if iv: # initialization vector or nonce (number used once)
            iv = self.get_encryption_iv( iv )
            encryptor = Crypto( AES(self.key), Crypto_modes.GCM(iv) ).encryptor()
            if header:
                encryptor.authenticate_additional_data(header)
            crypted_text = encryptor.update(raw) + encryptor.finalize()
            crypted_text = iv + crypted_text + encryptor.tag
        else:
            if pad: raw = self._pad(raw, 16)
            encryptor = Crypto( AES(self.key), Crypto_modes.ECB() ).encryptor()
            crypted_text = encryptor.update(raw) + encryptor.finalize()

        return base64.b64encode(crypted_text) if use_base64 else crypted_text

    def decrypt(self, enc, use_base64=True, decode_text=True, verify_padding=False, iv=False, header=None, tag=None):
        if not iv:
            if use_base64:
                enc = base64.b64decode(enc)
            if len(enc) % 16 != 0:
                raise ValueError("invalid length: %d" % len(enc))
        if iv:
            iv, enc = self.get_decryption_iv( iv, enc )
            if tag is None:
                decryptor = Crypto( AES(self.key), Crypto_modes.CTR(iv + b'\x00\x00\x00\x02') ).decryptor()
            else:
                decryptor = Crypto( AES(self.key), Crypto_modes.GCM(iv, tag) ).decryptor()
            if header and (tag is not None):
                decryptor.authenticate_additional_data( header )
            raw = decryptor.update( enc ) + decryptor.finalize()
        else:
            decryptor = Crypto( AES(self.key), Crypto_modes.ECB() ).decryptor()
            raw = decryptor.update( enc ) + decryptor.finalize()
            raw = self._unpad(raw, verify_padding)
        return raw.decode("utf-8") if decode_text else raw

class AESCipher(_AESCipher_pyca):
    CRYPTOLIB = 'pyca/cryptography'
    CRYPTOLIB_VER = Crypto_version
    CRYPTOLIB_HAS_GCM = getattr( Crypto_modes, 'GCM', False )
