# Vendored: tinytuya protocol core

These files are a reviewed copy of part of [tinytuya](https://github.com/jasonacox/tinytuya)
(MIT licence, see `LICENSE`). They cover only the Tuya message framing and encryption.
The connection itself (session key, requests, heartbeats, reconnecting) is our own code,
in `../protocol.py`.

They are kept in this repository on purpose, instead of installing tinytuya from PyPI:
the code that runs is the code that was reviewed. A pinned PyPI version can still get new
files added to it later.

- Source: tag `v1.22.1`, commit `60ace02c53034d49c97267cc4719f04456e23689`, folder `tinytuya/core/`
- Copied: 2026-12-29
- Reviewed: every line of the copied files, plus the parts of `XenonDevice.py` that use them
  (session key negotiation, encoding, decoding, receiving), which `../protocol.py` reimplements.

## Files

| File | Source sha256 | State |
|---|---|---|
| `header.py` | `4ebe817e777565eda70918d6ab9b791e41a9e73eda516ba5fea662ccd3310a47` | unchanged |
| `command_types.py` | `446c71f778c4aadcb751356968ffb744c2b47070309b86b5fda66a380dba5fad` | unchanged |
| `exceptions.py` | `8dbe686c75fe2aca347bed8b4a396075a54927d9e9461938a0eaf5f683513099` | unchanged |
| `const.py` | `875eb71a086814625845b1518eae628fa751ad648985eb2b1cf36c38cc828e4e` | unchanged |
| `message_helper.py` | `158c14953482071f8e60250b36c208b5e381640a5e8629d1d076d91bcf737283` | unchanged |
| `crypto_helper.py` | `3104250232343328c25e43718cb2eb192539cd011d72fbe8e90a125778ed0910` | changed, see below |
| `LICENSE` | from the repository root at the same tag | unchanged |

`__init__.py` is ours (one docstring line), so the package does not import the rest of
tinytuya.

## Changes to `crypto_helper.py`

1. Only `cryptography` (pyca) is used; Home Assistant ships it. The fallbacks to
   PyCryptodome, PyCrypto and pyaes are removed.
2. The GCM nonce is always random. The original used the fixed nonce `b'0123456789ab'`
   whenever debug logging was on, which reuses a nonce under one session key and weakens
   AES-GCM. That was the one security problem found in the review.

## Review notes

- No network, file, process or environment access in the copied files. Imports: the Python
  standard library and `cryptography`.
- `message_helper.unpack_message()` reports a failed GCM check as `crc_good = False` instead
  of raising. `../protocol.py` rejects any such frame.
- tinytuya's `XenonDevice` logs the session key and decrypted payloads at debug level. That
  code is not copied, and `../protocol.py` never logs keys or payload bytes.

## Updating

Copy the same files from a newer tag, compare them with this copy, review the diff, reapply
the two changes above, and update the table.
