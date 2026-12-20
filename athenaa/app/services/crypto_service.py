"""Layanan kriptografi multi-tahap kustom penuh (Cryptii-grade) untuk Athenaa Crypto Lab (/crypto)."""

from __future__ import annotations

import base64
import hashlib
import math
import re
import secrets
import string
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, Union

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305

RSA_MAX_PLAINTEXT_BYTES = 190
RSA_HASH_MAX_BYTES: Dict[str, int] = {
    "sha256": 190,
    "sha1": 214,
    "sha512": 126,
}
COPRIME_26 = (3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25)

DEFAULT_ALPHA_LOWER = "abcdefghijklmnopqrstuvwxyz"
ALPHABET_PRESETS: List[Dict[str, str]] = [
    {"id": "az", "label": "Latin a-z (26)", "value": "abcdefghijklmnopqrstuvwxyz"},
    {"id": "az09", "label": "Alfanumerik a-z0-9 (36)", "value": "abcdefghijklmnopqrstuvwxyz0123456789"},
    {"id": "az_space", "label": "a-z + Spasi (27)", "value": "abcdefghijklmnopqrstuvwxyz "},
    {
        "id": "base64",
        "label": "Base64 Lengkap (65)",
        "value": "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=",
    },
    {
        "id": "ascii95",
        "label": "ASCII Printable (95)",
        "value": "".join(chr(c) for c in range(32, 127)),
    },
]

_SUBSTITUTION_OPTION_FIELDS: List[Dict[str, Any]] = [
    {
        "name": "alphabet",
        "label": "Alphabet",
        "type": "alphabet",
        "default": DEFAULT_ALPHA_LOWER,
        "placeholder": "Contoh: abcdefghijklmnopqrstuvwxyz atau aku tmpn",
    },
    {
        "name": "case_strategy",
        "label": "Case Strategy",
        "type": "select",
        "default": "maintain",
        "choices": [
            {"value": "maintain", "label": "Maintain case"},
            {"value": "ignore", "label": "Ignore case"},
            {"value": "strict", "label": "Strict (A != a)"},
        ],
    },
    {
        "name": "foreign_chars",
        "label": "Foreign Chars",
        "type": "select",
        "default": "include",
        "choices": [
            {"value": "include", "label": "Include (Pertahankan)"},
            {"value": "ignore", "label": "Ignore (Abaikan)"},
        ],
    },
]


@dataclass
class AlgorithmInfo:
    id: str
    label: str
    category: str
    description: str
    key_placeholder: str
    key_hint: str
    key_type: str
    produces_base64: bool = False
    is_modern: bool = False
    key_required: bool = True
    multiline_key: bool = False
    default_options: Dict[str, Any] = field(default_factory=dict)
    option_fields: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class PipelineStage:
    algorithm: str
    key: str = ""
    options: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PipelineResult:
    result: str
    result_bytes: bytes
    trace: List[str]
    trace_steps: List[Dict[str, Any]]


@dataclass
class PresetPipeline:
    id: str
    name: str
    description: str
    stages: List[PipelineStage]


class PipelineCompatibilityError(ValueError):
    """Error inkompatibilitas urutan algoritma beserta indeks tahap yang bermasalah."""

    def __init__(self, stage_index: int, message: str) -> None:
        super().__init__(message)
        self.stage_index = stage_index


_STD_SUB_DEFAULTS = {
    "alphabet": DEFAULT_ALPHA_LOWER,
    "case_strategy": "maintain",
    "foreign_chars": "include",
}

ALGORITHMS: Dict[str, AlgorithmInfo] = {
    "caesar": AlgorithmInfo(
        id="caesar",
        label="Caesar / Shift Cipher",
        category="Klasik : Substitusi",
        description="Pergeseran karakter pada alfabet kustom sejauh nilai shift, huruf shift, atau kata kunci (Keyed Caesar).",
        key_placeholder="Angka shift (mis. 10, -3), huruf shift, atau kata kunci",
        key_hint="Mendukung angka shift, karakter alfabet, atau kata kunci + Alphabet kustom ala Cryptii.",
        key_type="caesar_shift",
        default_options=dict(_STD_SUB_DEFAULTS),
        option_fields=list(_SUBSTITUTION_OPTION_FIELDS),
    ),
    "rot13": AlgorithmInfo(
        id="rot13",
        label="ROT13 / ROT-N Cipher",
        category="Klasik : Substitusi",
        description="Rotasi simetris setengah alfabet (ROT13 huruf, ROT5 angka, ROT18 gabungan, ROT47 ASCII, atau alfabet kustom).",
        key_placeholder="Opsional: angka shift kustom (kosongkan untuk setengah alfabet)",
        key_hint="Pilih varian ROT atau kustomisasi Alphabet tanpa wajib mengisi kunci.",
        key_type="none",
        key_required=False,
        default_options={"variant": "rot13", **_STD_SUB_DEFAULTS},
        option_fields=[
            {
                "name": "variant",
                "label": "Varian ROT",
                "type": "select",
                "default": "rot13",
                "choices": [
                    {"value": "rot13", "label": "ROT13 (a-z, shift 13)"},
                    {"value": "rot5", "label": "ROT5 (0-9, shift 5)"},
                    {"value": "rot18", "label": "ROT18 (a-z + 0-9)"},
                    {"value": "rot47", "label": "ROT47 (ASCII !-~)"},
                    {"value": "custom", "label": "Custom Alphabet (M/2)"},
                ],
            },
            *_SUBSTITUTION_OPTION_FIELDS,
        ],
    ),
    "atbash": AlgorithmInfo(
        id="atbash",
        label="Atbash Mirror Cipher",
        category="Klasik : Substitusi",
        description="Substitusi cermin urutan karakter dari ujung awal ke ujung akhir pada alfabet yang dipilih.",
        key_placeholder="Otomatis (cermin alfabet aktif)",
        key_hint="Tidak membutuhkan kunci; membalik indeks karakter pada Alphabet aktif.",
        key_type="none",
        key_required=False,
        default_options=dict(_STD_SUB_DEFAULTS),
        option_fields=list(_SUBSTITUTION_OPTION_FIELDS),
    ),
    "affine": AlgorithmInfo(
        id="affine",
        label="Affine Cipher",
        category="Klasik : Substitusi",
        description="Substitusi modular E(x) = (a*x + b) mod M dengan gcd(a, M) = 1 mengikuti panjang Alphabet aktif.",
        key_placeholder="Pasangan angka a,b (Slope a, Intercept b) atau Generate Key",
        key_hint="Dua bilangan bulat a,b dengan nilai a koprima terhadap panjang Alphabet M.",
        key_type="pair_int",
        default_options=dict(_STD_SUB_DEFAULTS),
        option_fields=list(_SUBSTITUTION_OPTION_FIELDS),
    ),
    "vigenere": AlgorithmInfo(
        id="vigenere",
        label="Vigenere Cipher",
        category="Klasik : Substitusi",
        description="Pergeseran polialfabetik dengan varian Standard, Variant Beaufort, atau Trithemius di atas Alphabet kustom.",
        key_placeholder="Masukkan kata/kalimat kunci atau klik Generate Key",
        key_hint="Karakter kunci mengikuti Alphabet aktif (spasi diabaikan otomatis bila bukan bagian Alphabet).",
        key_type="string",
        default_options={"variant": "standard", **_STD_SUB_DEFAULTS},
        option_fields=[
            {
                "name": "variant",
                "label": "Varian Vigenere",
                "type": "select",
                "default": "standard",
                "choices": [
                    {"value": "standard", "label": "Standard Vigenere (P + K)"},
                    {"value": "variant_beaufort", "label": "Variant Beaufort (P - K)"},
                    {"value": "trithemius", "label": "Trithemius (Tanpa Kunci)"},
                ],
            },
            *_SUBSTITUTION_OPTION_FIELDS,
        ],
    ),
    "beaufort": AlgorithmInfo(
        id="beaufort",
        label="Beaufort Cipher",
        category="Klasik : Substitusi",
        description="Cipher polialfabetik resiprokal C = (K - P) mod M menggunakan kata kunci pada Alphabet aktif.",
        key_placeholder="Masukkan kata/kalimat kunci atau klik Generate Key",
        key_hint="Mendukung kata/kalimat kunci bebas yang memuat karakter Alphabet aktif.",
        key_type="string",
        default_options=dict(_STD_SUB_DEFAULTS),
        option_fields=list(_SUBSTITUTION_OPTION_FIELDS),
    ),
    "autokey": AlgorithmInfo(
        id="autokey",
        label="Autokey Cipher",
        category="Klasik : Substitusi",
        description="Pengembangan Vigenere yang menyambung kata kunci primer dengan karakter plaintext pada Alphabet aktif.",
        key_placeholder="Masukkan kata kunci primer atau klik Generate Key",
        key_hint="Kata kunci primer minimal 1 karakter dari Alphabet aktif.",
        key_type="string",
        default_options=dict(_STD_SUB_DEFAULTS),
        option_fields=list(_SUBSTITUTION_OPTION_FIELDS),
    ),
    "gronsfeld": AlgorithmInfo(
        id="gronsfeld",
        label="Gronsfeld Cipher",
        category="Klasik : Substitusi",
        description="Pergeseran polialfabetik berbasis deret angka numerik atau indeks karakter di atas Alphabet kustom.",
        key_placeholder="Deret digit (mis. 69374), angka koma (10,3,7), atau kata",
        key_hint="Mendukung deret digit 0-9, daftar angka dipisah koma, atau karakter Alphabet.",
        key_type="digits",
        default_options=dict(_STD_SUB_DEFAULTS),
        option_fields=list(_SUBSTITUTION_OPTION_FIELDS),
    ),
    "polyalphabetic": AlgorithmInfo(
        id="polyalphabetic",
        label="Polyalphabetic Substitution",
        category="Klasik : Substitusi",
        description="Substitusi multi-kunci berantai (K1 -> K2 -> K3 ...); mendukung tombol Reverse (Bawah -> Atas) di tiap tabel K.",
        key_placeholder="Masukkan 1+ baris kata kunci K1, K2, K3 (huruf kembar otomatis disaring)",
        key_hint="Tiap baris menjadi tabel K1, K2, dst. secara berantai; huruf kembar otomatis dihapus dan tiap K bisa di-Reverse.",
        key_type="permutation",
        multiline_key=True,
        default_options={"reverse_tables": "", **_STD_SUB_DEFAULTS},
        option_fields=list(_SUBSTITUTION_OPTION_FIELDS),
    ),
    "playfair": AlgorithmInfo(
        id="playfair",
        label="Playfair Cipher (5x5 / 6x6)",
        category="Klasik : Matriks & Transposisi",
        description="Enkripsi digraf matriks 5x5 (A-Z dengan penggabungan huruf kustom) atau 6x6 (A-Z + 0-9 penuh).",
        key_placeholder="Masukkan kata kunci matriks atau klik Generate Key",
        key_hint="Grid 5x5 menggabung huruf (default J->I); Grid 6x6 mendukung huruf J dan angka 0-9 secara utuh.",
        key_type="matrix",
        default_options={
            "grid_mode": "5x5",
            "replace_from": "J",
            "replace_to": "I",
            "filler_char": "X",
            "foreign_chars": "ignore",
        },
        option_fields=[
            {
                "name": "grid_mode",
                "label": "Ukuran Matriks",
                "type": "select",
                "default": "5x5",
                "choices": [
                    {"value": "5x5", "label": "Matriks 5x5 (A-Z)"},
                    {"value": "6x6", "label": "Matriks 6x6 (A-Z + 0-9)"},
                ],
            },
            {
                "name": "replace_from",
                "label": "Gabung Huruf (5x5)",
                "type": "short_text",
                "default": "J",
                "max_length": 1,
            },
            {
                "name": "replace_to",
                "label": "Menjadi Huruf (5x5)",
                "type": "short_text",
                "default": "I",
                "max_length": 1,
            },
            {
                "name": "filler_char",
                "label": "Karakter Filler",
                "type": "short_text",
                "default": "X",
                "max_length": 1,
            },
            {
                "name": "foreign_chars",
                "label": "Foreign Chars",
                "type": "select",
                "default": "ignore",
                "choices": [
                    {"value": "ignore", "label": "Ignore (Klasik Digraf)"},
                    {"value": "include", "label": "Include (Pertahankan Spasi/Simbol)"},
                ],
            },
        ],
    ),
    "hill": AlgorithmInfo(
        id="hill",
        label="Hill Cipher (Matriks 2x2 / 3x3)",
        category="Klasik : Matriks & Transposisi",
        description="Perkalian vektor karakter dengan matriks 2x2 atau 3x3 modulo M menggunakan kunci angka maupun kata huruf.",
        key_placeholder="4 / 9 angka koma (3,3,2,5) ATAU 4 / 9 huruf kunci (mis. GYBN)",
        key_hint="Bisa diisi 4 angka / 4 huruf (2x2) atau 9 angka / 9 huruf (3x3) yang memiliki invers modulo M.",
        key_type="matrix_int",
        default_options={
            "alphabet": DEFAULT_ALPHA_LOWER,
            "pad_char": "X",
            "foreign_chars": "ignore",
            "matrix_size": "2x2",
        },
        option_fields=[
            {
                "name": "matrix_size",
                "label": "Ordo Generator",
                "type": "select",
                "default": "2x2",
                "choices": [
                    {"value": "2x2", "label": "2x2 (4 elemen)"},
                    {"value": "3x3", "label": "3x3 (9 elemen)"},
                ],
            },
            {
                "name": "alphabet",
                "label": "Alphabet",
                "type": "alphabet",
                "default": DEFAULT_ALPHA_LOWER,
                "placeholder": "Default: abcdefghijklmnopqrstuvwxyz",
            },
            {
                "name": "pad_char",
                "label": "Karakter Padding",
                "type": "short_text",
                "default": "X",
                "max_length": 1,
            },
            {
                "name": "foreign_chars",
                "label": "Foreign Chars",
                "type": "select",
                "default": "ignore",
                "choices": [
                    {"value": "ignore", "label": "Ignore (Klasik Kapital)"},
                    {"value": "include", "label": "Include (Pertahankan Spasi & Case)"},
                ],
            },
        ],
    ),
    "block_transposition": AlgorithmInfo(
        id="block_transposition",
        label="Block Transposition",
        category="Klasik : Matriks & Transposisi",
        description="Membagi teks menjadi N blok berurutan (B1..BN) sesuai panjang kunci lalu menyusun ulang posisi blok mengikuti urutan kunci.",
        key_placeholder="Urutan blok angka (mis. 52143 atau 2,5,4,3,1,7,6) atau kata kunci",
        key_hint="Membagi teks ke blok B1..BN lalu menukar urutan blok sesuai angka kunci (mis. 52143 -> B5 B2 B1 B4 B3).",
        key_type="permutation",
        default_options={"pad_mode": "pad", "pad_char": "X", "block_size": 0},
        option_fields=[
            {
                "name": "pad_mode",
                "label": "Mode Padding",
                "type": "select",
                "default": "pad",
                "choices": [
                    {"value": "pad", "label": "Pad Blok Rata (Standar)"},
                    {"value": "none", "label": "Tanpa Padding (Panjang Eksak)"},
                ],
            },
            {
                "name": "pad_char",
                "label": "Karakter Padding",
                "type": "short_text",
                "default": "X",
                "max_length": 1,
            },
            {
                "name": "block_size",
                "label": "Karakter per Blok (0 = Otomatis)",
                "type": "number",
                "default": 0,
                "min": 0,
                "max": 64,
            },
        ],
    ),
    "columnar_transposition": AlgorithmInfo(
        id="columnar_transposition",
        label="Columnar Transposition",
        category="Klasik : Matriks & Transposisi",
        description="Menyusun teks ke dalam grid N kolom lalu membaca secara vertikal per peringkat kolom (Regular / Irregular).",
        key_placeholder="Urutan angka kolom atau kata/kalimat kunci bebas",
        key_hint="Pilih Irregular (Tanpa Padding) untuk dekripsi presisi tanpa tambahan karakter X di akhir.",
        key_type="permutation",
        default_options={"pad_mode": "pad", "pad_char": "X"},
        option_fields=[
            {
                "name": "pad_mode",
                "label": "Mode Kolom",
                "type": "select",
                "default": "pad",
                "choices": [
                    {"value": "pad", "label": "Regular (Pad Karakter)"},
                    {"value": "none", "label": "Irregular (Tanpa Padding)"},
                ],
            },
            {
                "name": "pad_char",
                "label": "Karakter Padding",
                "type": "short_text",
                "default": "X",
                "max_length": 1,
            },
        ],
    ),
    "rail_fence": AlgorithmInfo(
        id="rail_fence",
        label="Rail Fence / Zigzag",
        category="Klasik : Matriks & Transposisi",
        description="Menyusun karakter secara diagonal naik-turun pada N baris rel dengan pengaturan Offset rel awal ala Cryptii.",
        key_placeholder="Jumlah rel (>= 2) atau klik Generate Key",
        key_hint="Bilangan bulat jumlah rel minimal 2, disertai opsi Offset fase awal (0..2R-3).",
        key_type="int",
        default_options={"offset": 0},
        option_fields=[
            {
                "name": "offset",
                "label": "Offset Awal",
                "type": "number",
                "default": 0,
                "min": 0,
                "max": 64,
            },
        ],
    ),
    "xor_stream": AlgorithmInfo(
        id="xor_stream",
        label="XOR Keystream",
        category="Modern & Stream (Output Terkode)",
        description="Operasi byte-level XOR berulang antara byte UTF-8 teks dan kunci dengan pilihan format kunci & encoding output.",
        key_placeholder="Passphrase teks bebas, hex (0x...), atau Base64",
        key_hint="Mendukung kunci teks UTF-8, Hex, maupun Base64.",
        key_type="bytes",
        produces_base64=True,
        is_modern=True,
        default_options={"key_format": "auto", "output_encoding": "base64"},
        option_fields=[
            {
                "name": "key_format",
                "label": "Format Kunci",
                "type": "select",
                "default": "auto",
                "choices": [
                    {"value": "auto", "label": "Auto (UTF-8 / 0xHex)"},
                    {"value": "utf8", "label": "Teks UTF-8"},
                    {"value": "hex", "label": "Hexadecimal"},
                    {"value": "base64", "label": "Base64"},
                ],
            },
            {
                "name": "output_encoding",
                "label": "Encoding Output",
                "type": "select",
                "default": "base64",
                "choices": [
                    {"value": "base64", "label": "Base64 Standar"},
                    {"value": "base64url", "label": "Base64 URL-Safe"},
                    {"value": "hex", "label": "Hexadecimal"},
                ],
            },
        ],
    ),
    "aes_gcm": AlgorithmInfo(
        id="aes_gcm",
        label="AES-256-GCM",
        category="Modern & Stream (Output Terkode)",
        description="Enkripsi terautentikasi AEAD 256-bit (nonce acak 12 byte + tag 16 byte) mendukung kunci Hex, Base64, atau Passphrase.",
        key_placeholder="64 char Hex, 44 char Base64, atau Passphrase teks bebas",
        key_hint="Mendukung kunci 32-byte (Hex/Base64) maupun Passphrase teks bebas (derivasi SHA-256) + AAD opsional.",
        key_type="hex",
        produces_base64=True,
        is_modern=True,
        default_options={"key_format": "auto", "aad": "", "output_encoding": "base64"},
        option_fields=[
            {
                "name": "key_format",
                "label": "Format Kunci",
                "type": "select",
                "default": "auto",
                "choices": [
                    {"value": "auto", "label": "Auto (Hex / Base64 / Passphrase)"},
                    {"value": "passphrase", "label": "Passphrase Teks (SHA-256)"},
                    {"value": "hex", "label": "Hex 64 Karakter (32B)"},
                    {"value": "base64", "label": "Base64 44 Karakter (32B)"},
                ],
            },
            {
                "name": "output_encoding",
                "label": "Encoding Output",
                "type": "select",
                "default": "base64",
                "choices": [
                    {"value": "base64", "label": "Base64 Standar"},
                    {"value": "base64url", "label": "Base64 URL-Safe"},
                    {"value": "hex", "label": "Hexadecimal"},
                ],
            },
            {
                "name": "aad",
                "label": "Associated Data (AAD Opsional)",
                "type": "text",
                "default": "",
                "placeholder": "Opsional: teks autentikasi tambahan (AAD)",
            },
        ],
    ),
    "chacha20_poly1305": AlgorithmInfo(
        id="chacha20_poly1305",
        label="ChaCha20-Poly1305",
        category="Modern & Stream (Output Terkode)",
        description="Stream cipher AEAD RFC 8439 256-bit (nonce 12 byte) mendukung kunci Hex, Base64, atau Passphrase teks.",
        key_placeholder="64 char Hex, 44 char Base64, atau Passphrase teks bebas",
        key_hint="Mendukung kunci 32-byte (Hex/Base64) maupun Passphrase teks bebas (derivasi SHA-256) + AAD opsional.",
        key_type="hex",
        produces_base64=True,
        is_modern=True,
        default_options={"key_format": "auto", "aad": "", "output_encoding": "base64"},
        option_fields=[
            {
                "name": "key_format",
                "label": "Format Kunci",
                "type": "select",
                "default": "auto",
                "choices": [
                    {"value": "auto", "label": "Auto (Hex / Base64 / Passphrase)"},
                    {"value": "passphrase", "label": "Passphrase Teks (SHA-256)"},
                    {"value": "hex", "label": "Hex 64 Karakter (32B)"},
                    {"value": "base64", "label": "Base64 44 Karakter (32B)"},
                ],
            },
            {
                "name": "output_encoding",
                "label": "Encoding Output",
                "type": "select",
                "default": "base64",
                "choices": [
                    {"value": "base64", "label": "Base64 Standar"},
                    {"value": "base64url", "label": "Base64 URL-Safe"},
                    {"value": "hex", "label": "Hexadecimal"},
                ],
            },
            {
                "name": "aad",
                "label": "Associated Data (AAD Opsional)",
                "type": "text",
                "default": "",
                "placeholder": "Opsional: teks autentikasi tambahan (AAD)",
            },
        ],
    ),
    "rsa_oaep": AlgorithmInfo(
        id="rsa_oaep",
        label="RSA-OAEP-2048",
        category="Modern & Stream (Output Terkode)",
        description="Kriptografi kunci publik asimetris 2048-bit dengan pilihan digest OAEP (SHA-256 / SHA-1 / SHA-512).",
        key_placeholder="Tempel kunci PEM 2048-bit (PUBLIC KEY untuk Encrypt, PRIVATE KEY untuk Decrypt)",
        key_hint="Gunakan PUBLIC KEY PEM untuk Encrypt dan PRIVATE KEY PEM untuk Decrypt.",
        key_type="pem",
        produces_base64=True,
        is_modern=True,
        multiline_key=True,
        default_options={"hash_algo": "sha256", "output_encoding": "base64"},
        option_fields=[
            {
                "name": "hash_algo",
                "label": "OAEP Hash Digest",
                "type": "select",
                "default": "sha256",
                "choices": [
                    {"value": "sha256", "label": "SHA-256 (Maks 190 B)"},
                    {"value": "sha1", "label": "SHA-1 (Maks 214 B)"},
                    {"value": "sha512", "label": "SHA-512 (Maks 126 B)"},
                ],
            },
            {
                "name": "output_encoding",
                "label": "Encoding Output",
                "type": "select",
                "default": "base64",
                "choices": [
                    {"value": "base64", "label": "Base64 Standar"},
                    {"value": "base64url", "label": "Base64 URL-Safe"},
                    {"value": "hex", "label": "Hexadecimal"},
                ],
            },
        ],
    ),
}

CLASSIC_ALGORITHMS = {aid for aid, info in ALGORITHMS.items() if not info.is_modern}
MODERN_ALGORITHMS = {aid for aid, info in ALGORITHMS.items() if info.is_modern}
BASE64_PRODUCERS = {aid for aid, info in ALGORITHMS.items() if info.produces_base64}


# ==============================================================================
# Core Custom-Alphabet & Case/Foreign-Char Engine (Cryptii-Compatible)
# ==============================================================================
def _normalize_sub_options(options: Optional[Dict[str, Any]]) -> Tuple[str, Dict[str, int], str, str]:
    opts = options or {}
    case_strategy = str(opts.get("case_strategy") or "maintain").strip().lower()
    if case_strategy not in ("maintain", "ignore", "strict"):
        case_strategy = "maintain"

    foreign_chars = str(opts.get("foreign_chars") or "include").strip().lower()
    if foreign_chars not in ("include", "ignore"):
        foreign_chars = "include"

    raw_alpha = opts.get("alphabet")
    if raw_alpha is None:
        raw_alpha = DEFAULT_ALPHA_LOWER
    else:
        raw_alpha = str(raw_alpha)

    seen: Set[str] = set()
    chars: List[str] = []
    for ch in raw_alpha:
        norm_ch = ch if case_strategy == "strict" else ch.lower()
        if norm_ch not in seen:
            seen.add(norm_ch)
            chars.append(norm_ch)

    if len(chars) < 2:
        raise ValueError("Alfabet kustom minimal harus memiliki 2 karakter unik")

    alphabet = "".join(chars)
    lookup = {ch: idx for idx, ch in enumerate(alphabet)}
    return alphabet, lookup, case_strategy, foreign_chars


def _apply_cased_char(src_ch: str, dst_ch: str, case_strategy: str) -> str:
    if case_strategy == "maintain" and dst_ch.isalpha():
        if src_ch.isupper():
            return dst_ch.upper()
        if src_ch.islower():
            return dst_ch.lower()
    return dst_ch


def _transform_stream_with_alphabet(
    text: str,
    alphabet: str,
    lookup: Dict[str, int],
    case_strategy: str,
    foreign_chars: str,
    step_fn: Callable[[int, int], int],
) -> str:
    m_len = len(alphabet)
    pos = 0
    out: List[str] = []
    for ch in text:
        probe = ch if case_strategy == "strict" else ch.lower()
        idx = lookup.get(probe)
        if idx is None:
            if foreign_chars != "ignore":
                out.append(ch)
            continue
        new_idx = step_fn(idx, pos) % m_len
        pos += 1
        out.append(_apply_cased_char(ch, alphabet[new_idx], case_strategy))
    return "".join(out)


def _extract_key_indices_in_alphabet(
    key: str,
    lookup: Dict[str, int],
    case_strategy: str,
    label: str,
) -> List[int]:
    if not key:
        raise ValueError(f"Kunci {label} tidak boleh kosong")
    indices: List[int] = []
    for ch in key:
        probe = ch if case_strategy == "strict" else ch.lower()
        if probe in lookup:
            indices.append(lookup[probe])
        elif ch.isspace():
            continue
        else:
            raise ValueError(f"Karakter kunci '{ch}' tidak terdapat pada Alphabet aktif untuk {label}")
    if not indices:
        raise ValueError(f"Kunci {label} wajib memuat minimal 1 karakter dari Alphabet aktif")
    return indices


# ==============================================================================
# 1. Substitution Ciphers (Caesar, ROT-N, Atbash, Affine, Vigenere, Beaufort, Autokey, Gronsfeld, Polyalphabetic)
# ==============================================================================
def caesar_transform(text: str, key: str, mode: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    m_len = len(alphabet)

    if not key or (not key.strip() and " " not in lookup):
        raise ValueError("Kunci shift Caesar tidak boleh kosong")

    stripped = key.strip()
    # 1. Integer shift (e.g. "10", "-3", "+7")
    if stripped and re.fullmatch(r"[+-]?\d+", stripped):
        shift = int(stripped) % m_len
        eff = shift if mode == "encrypt" else (-shift) % m_len
        return _transform_stream_with_alphabet(
            text, alphabet, lookup, case_strategy, foreign_chars, lambda idx, _pos: idx + eff
        )

    # 2. Single-character shift in active alphabet (e.g. "D" -> 3, or " " if space is in alphabet)
    single_candidate = key if len(key) == 1 else (stripped if len(stripped) == 1 else "")
    if len(single_candidate) == 1:
        probe = single_candidate if case_strategy == "strict" else single_candidate.lower()
        if probe not in lookup:
            raise ValueError(f"Karakter shift '{single_candidate}' tidak terdapat di dalam Alphabet aktif")
        shift = lookup[probe]
        eff = shift if mode == "encrypt" else (-shift) % m_len
        return _transform_stream_with_alphabet(
            text, alphabet, lookup, case_strategy, foreign_chars, lambda idx, _pos: idx + eff
        )

    # 3. Keyword Caesar (e.g. "aku ganteng" -> keyed permutation alphabet)
    kw_seen: Set[str] = set()
    kw_chars: List[str] = []
    for ch in key:
        probe = ch if case_strategy == "strict" else ch.lower()
        if probe in lookup and probe not in kw_seen:
            kw_seen.add(probe)
            kw_chars.append(probe)
        elif not ch.isspace() and probe not in lookup:
            raise ValueError(
                f"Karakter '{ch}' pada kunci Caesar tidak ada di Alphabet aktif (isi angka shift atau kata dari Alphabet)"
            )

    if not kw_chars:
        raise ValueError("Kunci Caesar harus berupa bilangan bulat, huruf shift, atau kata kunci")

    keyed_list = kw_chars + [c for c in alphabet if c not in kw_seen]
    extra_shift = 0
    if options and options.get("shift") is not None and str(options.get("shift")).strip() != "":
        try:
            extra_shift = int(str(options["shift"]).strip()) % m_len
        except ValueError:
            extra_shift = 0
    if extra_shift:
        keyed_list = keyed_list[extra_shift:] + keyed_list[:extra_shift]

    # Ensure non-identity shift if keyword happens to start in exact alphabetical prefix order (e.g. "abc")
    if keyed_list == list(alphabet):
        shift_fb = len(kw_chars) % m_len or 1
        keyed_list = keyed_list[shift_fb:] + keyed_list[:shift_fb]

    if mode == "encrypt":
        return _transform_stream_with_alphabet(
            text,
            alphabet,
            lookup,
            case_strategy,
            foreign_chars,
            lambda idx, _pos: lookup[keyed_list[idx]],
        )
    rev_map = {ch: i for i, ch in enumerate(keyed_list)}
    return _transform_stream_with_alphabet(
        text,
        alphabet,
        lookup,
        case_strategy,
        foreign_chars,
        lambda idx, _pos: rev_map[alphabet[idx]],
    )


def caesar_encrypt(text: str, shift: int, options: Optional[Dict[str, Any]] = None) -> str:
    return caesar_transform(text, str(shift), "encrypt", options)


def caesar_decrypt(text: str, shift: int, options: Optional[Dict[str, Any]] = None) -> str:
    return caesar_transform(text, str(shift), "decrypt", options)


def rot_transform(text: str, key: str, mode: str, options: Optional[Dict[str, Any]] = None) -> str:
    opts = dict(options or {})
    variant = str(opts.get("variant") or "rot13").strip().lower()
    raw_alpha = opts.get("alphabet")
    custom_alpha_override = raw_alpha is not None and str(raw_alpha) != DEFAULT_ALPHA_LOWER

    if variant == "rot5" and not custom_alpha_override:
        sub_opts = {**opts, "alphabet": "0123456789"}
        return caesar_transform(text, key.strip() or "5", mode, sub_opts)

    if variant == "rot47" and not custom_alpha_override:
        ascii47 = "".join(chr(c) for c in range(33, 127))
        sub_opts = {**opts, "alphabet": ascii47, "case_strategy": "strict"}
        return caesar_transform(text, key.strip() or "47", mode, sub_opts)

    if variant == "rot18" and not custom_alpha_override:
        foreign = str(opts.get("foreign_chars") or "include").strip().lower()
        case_st = str(opts.get("case_strategy") or "maintain").strip().lower()
        out: List[str] = []
        for ch in text:
            if "0" <= ch <= "9":
                out.append(chr((ord(ch) - 48 + 5) % 10 + 48))
            elif "A" <= ch <= "Z" or "a" <= ch <= "z":
                mapped = chr((ord(ch.lower()) - 97 + 13) % 26 + 97)
                out.append(_apply_cased_char(ch, mapped, case_st))
            elif foreign != "ignore":
                out.append(ch)
        return "".join(out)

    alphabet, _, _, _ = _normalize_sub_options(opts)
    default_shift = len(alphabet) // 2
    shift_str = key.strip() if key and key.strip() else str(default_shift)
    return caesar_transform(text, shift_str, mode, opts)


def atbash_transform(text: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    m_len = len(alphabet)
    return _transform_stream_with_alphabet(
        text, alphabet, lookup, case_strategy, foreign_chars, lambda idx, _pos: (m_len - 1 - idx)
    )


def _parse_affine_key(key: str, modulus: int = 26) -> Tuple[int, int]:
    parts = [p for p in re.split(r"[\s,;]+", key.strip()) if p]
    if len(parts) != 2:
        raise ValueError("Kunci Affine wajib berupa dua bilangan bulat 'a,b'")
    try:
        a_val, b_val = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValueError("Kunci Affine 'a,b' wajib berupa bilangan bulat") from exc
    if math.gcd(a_val % modulus, modulus) != 1:
        valid_a = [str(n) for n in range(1, min(modulus, 40)) if math.gcd(n, modulus) == 1][:10]
        hint = ", ".join(valid_a)
        raise ValueError(
            f"Nilai Slope a={a_val} tidak koprima dengan panjang Alphabet ({modulus}); pilih nilai seperti: {hint}"
        )
    return a_val % modulus, b_val % modulus


def affine_encrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    m_len = len(alphabet)
    a_val, b_val = _parse_affine_key(key, m_len)
    return _transform_stream_with_alphabet(
        text, alphabet, lookup, case_strategy, foreign_chars, lambda idx, _pos: a_val * idx + b_val
    )


def affine_decrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    m_len = len(alphabet)
    a_val, b_val = _parse_affine_key(key, m_len)
    a_inv = pow(a_val, -1, m_len)
    return _transform_stream_with_alphabet(
        text, alphabet, lookup, case_strategy, foreign_chars, lambda idx, _pos: a_inv * (idx - b_val)
    )


def vigenere_transform(text: str, key: str, mode: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    variant = str((options or {}).get("variant") or "standard").strip().lower()

    if variant == "trithemius":
        sign = 1 if mode == "encrypt" else -1
        return _transform_stream_with_alphabet(
            text, alphabet, lookup, case_strategy, foreign_chars, lambda idx, pos: idx + sign * pos
        )

    k_indices = _extract_key_indices_in_alphabet(key, lookup, case_strategy, "Vigenere")
    k_len = len(k_indices)
    if variant == "variant_beaufort":
        sign = -1 if mode == "encrypt" else 1
    else:
        sign = 1 if mode == "encrypt" else -1

    return _transform_stream_with_alphabet(
        text,
        alphabet,
        lookup,
        case_strategy,
        foreign_chars,
        lambda idx, pos: idx + sign * k_indices[pos % k_len],
    )


def vigenere_encrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return vigenere_transform(text, key, "encrypt", options)


def vigenere_decrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return vigenere_transform(text, key, "decrypt", options)


def beaufort_transform(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    k_indices = _extract_key_indices_in_alphabet(key, lookup, case_strategy, "Beaufort")
    k_len = len(k_indices)
    return _transform_stream_with_alphabet(
        text,
        alphabet,
        lookup,
        case_strategy,
        foreign_chars,
        lambda idx, pos: k_indices[pos % k_len] - idx,
    )


def autokey_transform(text: str, key: str, mode: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    m_len = len(alphabet)
    stream = list(_extract_key_indices_in_alphabet(key, lookup, case_strategy, "Autokey"))
    pos = 0
    out: List[str] = []
    for ch in text:
        probe = ch if case_strategy == "strict" else ch.lower()
        idx = lookup.get(probe)
        if idx is None:
            if foreign_chars != "ignore":
                out.append(ch)
            continue
        if mode == "encrypt":
            out_idx = (idx + stream[pos]) % m_len
            stream.append(idx)
        else:
            out_idx = (idx - stream[pos]) % m_len
            stream.append(out_idx)
        pos += 1
        out.append(_apply_cased_char(ch, alphabet[out_idx], case_strategy))
    return "".join(out)


def autokey_encrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return autokey_transform(text, key, "encrypt", options)


def autokey_decrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return autokey_transform(text, key, "decrypt", options)


def _parse_gronsfeld_shifts(
    key: str,
    lookup: Dict[str, int],
    case_strategy: str,
) -> List[int]:
    if not key or not key.strip():
        raise ValueError("Kunci Gronsfeld tidak boleh kosong")
    stripped = key.strip()
    if "," in stripped or ";" in stripped:
        parts = [p for p in re.split(r"[\s,;]+", stripped) if p]
        if parts and all(re.fullmatch(r"[+-]?\d+", p) for p in parts):
            return [int(p) for p in parts]
    compact = re.sub(r"\s+", "", stripped)
    if compact.isdigit():
        return [int(d) for d in compact]
    return _extract_key_indices_in_alphabet(key, lookup, case_strategy, "Gronsfeld")


def gronsfeld_transform(text: str, key: str, mode: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    shifts = _parse_gronsfeld_shifts(key, lookup, case_strategy)
    s_len = len(shifts)
    sign = 1 if mode == "encrypt" else -1
    return _transform_stream_with_alphabet(
        text,
        alphabet,
        lookup,
        case_strategy,
        foreign_chars,
        lambda idx, pos: idx + sign * shifts[pos % s_len],
    )


def gronsfeld_encrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return gronsfeld_transform(text, key, "encrypt", options)


def gronsfeld_decrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return gronsfeld_transform(text, key, "decrypt", options)


def _parse_polyalphabetic_tables(
    key_text: str,
    alphabet: str,
    lookup: Dict[str, int],
    case_strategy: str,
) -> List[List[int]]:
    if not key_text or not key_text.strip():
        raise ValueError("Kunci Polyalphabetic tidak boleh kosong")
    raw_parts = [p for p in re.split(r"[\r\n,]+", key_text.strip()) if p.strip()]
    if not raw_parts:
        raise ValueError("Masukkan minimal 1 baris tabel atau kata kunci Polyalphabetic")
    if len(raw_parts) > 16:
        raise ValueError("Jumlah tabel Polyalphabetic melebihi batas maksimal (16 tabel)")

    tables: List[List[int]] = []
    for row_idx, part in enumerate(raw_parts):
        seen: Set[str] = set()
        row_chars: List[str] = []
        for ch in part:
            probe = ch if case_strategy == "strict" else ch.lower()
            if probe in lookup:
                if probe not in seen:
                    seen.add(probe)
                    row_chars.append(probe)
            elif ch.isspace():
                continue
            else:
                raise ValueError(
                    f"Karakter '{ch}' pada baris kunci ke-{row_idx + 1} tidak ditemukan di Alphabet aktif"
                )
        if not row_chars:
            raise ValueError(f"Baris kunci ke-{row_idx + 1} tidak memuat karakter Alphabet aktif")
        full_row = row_chars + [c for c in alphabet if c not in seen]
        tables.append([lookup[c] for c in full_row])
    return tables


def _parse_reversed_table_set(options: Optional[Dict[str, Any]]) -> Set[int]:
    if not options:
        return set()
    raw = options.get("reverse_tables")
    if not raw:
        return set()
    if isinstance(raw, (list, tuple, set)):
        out: Set[int] = set()
        for item in raw:
            try:
                val = int(item)
                if val >= 1:
                    out.add(val)
            except (TypeError, ValueError):
                continue
        return out
    parts = [p.strip() for p in re.split(r"[\s,;]+", str(raw).strip()) if p.strip()]
    result: Set[int] = set()
    for p in parts:
        if p.isdigit() and int(p) >= 1:
            result.add(int(p))
    return result


def polyalphabetic_transform(text: str, key_text: str, mode: str, options: Optional[Dict[str, Any]] = None) -> str:
    alphabet, lookup, case_strategy, foreign_chars = _normalize_sub_options(options)
    tables = _parse_polyalphabetic_tables(key_text, alphabet, lookup, case_strategy)
    reversed_set = _parse_reversed_table_set(options)
    m_len = len(alphabet)

    inv_tables: List[List[int]] = []
    for tbl in tables:
        rev = [0] * m_len
        for src_i, dst_i in enumerate(tbl):
            rev[dst_i] = src_i
        inv_tables.append(rev)

    # Chained multi-table substitution: K1 -> K2 -> ... -> KN on encrypt, KN -> ... -> K1 on decrypt.
    table_indices = list(range(len(tables))) if mode == "encrypt" else list(range(len(tables) - 1, -1, -1))
    current = text
    for t_idx in table_indices:
        is_rev = (t_idx + 1) in reversed_set
        use_inverse_map = is_rev if mode == "encrypt" else (not is_rev)
        active_map = inv_tables[t_idx] if use_inverse_map else tables[t_idx]
        current = _transform_stream_with_alphabet(
            current,
            alphabet,
            lookup,
            case_strategy,
            foreign_chars,
            lambda idx, _pos, tbl_map=active_map: tbl_map[idx],
        )
    return current


def polyalphabetic_encrypt(text: str, key_text: str, options: Optional[Dict[str, Any]] = None) -> str:
    return polyalphabetic_transform(text, key_text, "encrypt", options)


def polyalphabetic_decrypt(text: str, key_text: str, options: Optional[Dict[str, Any]] = None) -> str:
    return polyalphabetic_transform(text, key_text, "decrypt", options)


# ==============================================================================
# 2. Matrix & Transposition Ciphers (Playfair 5x5/6x6, Hill, Block/Columnar, Rail Fence)
# ==============================================================================
def _resolve_playfair_grid(keyword: str, options: Optional[Dict[str, Any]]) -> Tuple[List[List[str]], int, str, str, str, str]:
    opts = options or {}
    grid_mode = str(opts.get("grid_mode") or "5x5").strip().lower()
    size = 6 if grid_mode == "6x6" else 5
    foreign_chars = str(opts.get("foreign_chars") or "ignore").strip().lower()
    if foreign_chars not in ("ignore", "include"):
        foreign_chars = "ignore"

    rep_from = str(opts.get("replace_from") or "J").strip().upper()[:1] or "J"
    rep_to = str(opts.get("replace_to") or "I").strip().upper()[:1] or "I"
    if size == 5:
        if not ("A" <= rep_from <= "Z") or not ("A" <= rep_to <= "Z") or rep_from == rep_to:
            rep_from, rep_to = "J", "I"
        base_pool = [ch for ch in string.ascii_uppercase if ch != rep_from]
    else:
        rep_from, rep_to = "", ""
        base_pool = list(string.ascii_uppercase + string.digits)

    allowed_set = set(base_pool)
    raw_kw = (keyword or "").upper()
    if size == 5 and rep_from:
        raw_kw = raw_kw.replace(rep_from, rep_to)

    kw_chars = [ch for ch in raw_kw if ch in allowed_set]
    if not kw_chars:
        raise ValueError(
            "Kunci Playfair wajib memuat minimal 1 huruf A-Z"
            + (" atau angka 0-9" if size == 6 else "")
        )

    seen: Set[str] = set()
    ordered: List[str] = []
    for ch in kw_chars + base_pool:
        if ch not in seen:
            seen.add(ch)
            ordered.append(ch)

    filler = str(opts.get("filler_char") or "X").strip().upper()[:1] or "X"
    if size == 5 and filler == rep_from:
        filler = rep_to
    if filler not in allowed_set:
        filler = "X" if "X" in allowed_set else base_pool[-1]

    matrix = [ordered[r * size:(r + 1) * size] for r in range(size)]
    return matrix, size, rep_from, rep_to, filler, foreign_chars


def _find_in_matrix(matrix: List[List[str]], ch: str) -> Tuple[int, int]:
    for r_idx, row in enumerate(matrix):
        for c_idx, val in enumerate(row):
            if val == ch:
                return r_idx, c_idx
    raise ValueError(f"Karakter {ch} tidak ditemukan dalam matriks Playfair")


def playfair_transform(text: str, keyword: str, mode: str, options: Optional[Dict[str, Any]] = None) -> str:
    matrix, size, rep_from, rep_to, filler, foreign_chars = _resolve_playfair_grid(keyword, options)
    allowed = {ch for row in matrix for ch in row}
    alt_filler = "Q" if (filler != "Q" and "Q" in allowed) else ("Z" if filler != "Z" and "Z" in allowed else matrix[0][0])

    def _norm_grid_char(ch: str) -> Optional[str]:
        up = ch.upper()
        if size == 5 and rep_from and up == rep_from:
            up = rep_to
        return up if up in allowed else None

    extracted: List[str] = []
    cases: List[bool] = []  # True if original was lowercase
    for ch in text:
        g_ch = _norm_grid_char(ch)
        if g_ch is not None:
            extracted.append(g_ch)
            cases.append(ch.islower())

    if not extracted:
        raise ValueError("Playfair membutuhkan minimal 1 karakter yang valid untuk matriks pada teks input")

    encrypt = mode == "encrypt"
    pairs: List[Tuple[str, str]] = []
    pair_cases: List[Tuple[bool, bool]] = []

    if not encrypt:
        if len(extracted) % 2 != 0:
            raise ValueError("Ciphertext Playfair harus memiliki jumlah karakter matriks genap")
        for i in range(0, len(extracted), 2):
            pairs.append((extracted[i], extracted[i + 1]))
            pair_cases.append((cases[i], cases[i + 1]))
    else:
        idx = 0
        while idx < len(extracted):
            first = extracted[idx]
            first_lower = cases[idx]
            if idx + 1 < len(extracted):
                second = extracted[idx + 1]
                if first == second:
                    pad = alt_filler if first == filler else filler
                    pairs.append((first, pad))
                    pair_cases.append((first_lower, first_lower))
                    idx += 1
                else:
                    pairs.append((first, second))
                    pair_cases.append((first_lower, cases[idx + 1]))
                    idx += 2
            else:
                pad = alt_filler if first == filler else filler
                pairs.append((first, pad))
                pair_cases.append((first_lower, first_lower))
                idx += 1

    shift = 1 if encrypt else -1
    transformed_chars: List[str] = []
    transformed_lowers: List[bool] = []
    for (a_ch, b_ch), (a_low, b_low) in zip(pairs, pair_cases):
        r1, c1 = _find_in_matrix(matrix, a_ch)
        r2, c2 = _find_in_matrix(matrix, b_ch)
        if r1 == r2:
            o1 = matrix[r1][(c1 + shift) % size]
            o2 = matrix[r2][(c2 + shift) % size]
        elif c1 == c2:
            o1 = matrix[(r1 + shift) % size][c1]
            o2 = matrix[(r2 + shift) % size][c2]
        else:
            o1 = matrix[r1][c2]
            o2 = matrix[r2][c1]
        transformed_chars.extend([o1, o2])
        transformed_lowers.extend([a_low, b_low])

    if foreign_chars == "ignore":
        return "".join(transformed_chars)

    # foreign_chars == "include": preserve spaces/punctuation positions & original letter case
    out: List[str] = []
    t_idx = 0
    for ch in text:
        if _norm_grid_char(ch) is not None and t_idx < len(transformed_chars):
            mc = transformed_chars[t_idx]
            is_low = transformed_lowers[t_idx]
            t_idx += 1
            out.append(mc.lower() if (is_low and mc.isalpha()) else mc)
        else:
            out.append(ch)
    while t_idx < len(transformed_chars):
        mc = transformed_chars[t_idx]
        is_low = transformed_lowers[t_idx]
        t_idx += 1
        out.append(mc.lower() if (is_low and mc.isalpha()) else mc)
    return "".join(out)


def playfair_encrypt(text: str, keyword: str, options: Optional[Dict[str, Any]] = None) -> str:
    return playfair_transform(text, keyword, "encrypt", options)


def playfair_decrypt(text: str, keyword: str, options: Optional[Dict[str, Any]] = None) -> str:
    return playfair_transform(text, keyword, "decrypt", options)


def _parse_hill_matrix(key: str, alphabet: str, lookup: Dict[str, int]) -> List[List[int]]:
    m_len = len(alphabet)
    stripped = key.strip()
    if not stripped:
        raise ValueError("Kunci matriks Hill tidak boleh kosong")

    parts = [p for p in re.split(r"[\s,;]+", stripped) if p]
    if len(parts) in (4, 9) and all(re.fullmatch(r"[+-]?\d+", p) for p in parts):
        nums = [int(p) % m_len for p in parts]
        size = 2 if len(nums) == 4 else 3
        return [nums[i * size:(i + 1) * size] for i in range(size)]

    # Support 4-char or 9-char keyword (e.g. "GYBN")
    kw_indices = [lookup[ch.lower()] for ch in stripped if not ch.isspace() and ch.lower() in lookup]
    non_space_len = len([ch for ch in stripped if not ch.isspace()])
    if len(kw_indices) == non_space_len and len(kw_indices) in (4, 9):
        size = 2 if len(kw_indices) == 4 else 3
        return [kw_indices[i * size:(i + 1) * size] for i in range(size)]

    raise ValueError(
        "Kunci Hill Cipher harus berisi 4 angka/huruf (matriks 2x2) atau 9 angka/huruf (matriks 3x3)"
    )


def _hill_det_and_adj(mat: List[List[int]], modulus: int) -> Tuple[int, List[List[int]]]:
    if len(mat) == 2:
        det = (mat[0][0] * mat[1][1] - mat[0][1] * mat[1][0]) % modulus
        adj = [
            [mat[1][1] % modulus, (-mat[0][1]) % modulus],
            [(-mat[1][0]) % modulus, mat[0][0] % modulus],
        ]
        return det, adj

    a, b, c = mat[0]
    d, e, f = mat[1]
    g, h, i = mat[2]
    det = (a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)) % modulus
    cof = [
        [(e * i - f * h), -(d * i - f * g), (d * h - e * g)],
        [-(b * i - c * h), (a * i - c * g), -(a * h - b * g)],
        [(b * f - c * e), -(a * f - c * d), (a * e - b * d)],
    ]
    adj = [[cof[r][col] % modulus for r in range(3)] for col in range(3)]
    return det, adj


def hill_transform(text: str, key: str, decrypt: bool, options: Optional[Dict[str, Any]] = None) -> str:
    opts = dict(options or {})
    foreign_chars = str(opts.get("foreign_chars") or "ignore").strip().lower()
    alphabet, lookup, _, _ = _normalize_sub_options({**opts, "case_strategy": "ignore"})
    m_len = len(alphabet)

    mat = _parse_hill_matrix(key, alphabet, lookup)
    det, adj = _hill_det_and_adj(mat, m_len)
    if math.gcd(det, m_len) != 1:
        raise ValueError(
            f"Determinan matriks Hill ({det} mod {m_len}) tidak koprima dengan {m_len} sehingga tidak memiliki invers dekripsi"
        )

    active_mat = mat
    if decrypt:
        det_inv = pow(det, -1, m_len)
        active_mat = [[(det_inv * val) % m_len for val in row] for row in adj]

    size = len(active_mat)
    raw_pad = str(opts.get("pad_char") or "X").strip().lower()[:1]
    pad_idx = lookup.get(raw_pad, m_len - 1)

    indices: List[int] = []
    cases: List[bool] = []
    for ch in text:
        idx = lookup.get(ch.lower())
        if idx is not None:
            indices.append(idx)
            cases.append(ch.islower())

    if not indices:
        raise ValueError("Hill Cipher membutuhkan minimal 1 karakter dari Alphabet aktif pada teks input")
    if decrypt and len(indices) % size != 0:
        raise ValueError(f"Panjang karakter ciphertext Hill ({len(indices)}) harus kelipatan {size}")
    while len(indices) % size != 0:
        indices.append(pad_idx)
        cases.append(cases[-1] if cases else False)

    out_chars: List[str] = []
    for start in range(0, len(indices), size):
        vec = indices[start:start + size]
        for row in active_mat:
            val = sum(row[col] * vec[col] for col in range(size)) % m_len
            out_chars.append(alphabet[val])

    if foreign_chars != "include":
        # Classic Hill convention: uppercase output when alphabet is alphabetic
        return "".join(c.upper() if c.isalpha() else c for c in out_chars)

    result: List[str] = []
    o_idx = 0
    for ch in text:
        if ch.lower() in lookup and o_idx < len(out_chars):
            mc = out_chars[o_idx]
            is_low = cases[o_idx]
            o_idx += 1
            result.append(mc.lower() if is_low else mc.upper())
        else:
            result.append(ch)
    while o_idx < len(out_chars):
        mc = out_chars[o_idx]
        is_low = cases[o_idx]
        o_idx += 1
        result.append(mc.lower() if is_low else mc.upper())
    return "".join(result)


def hill_encrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return hill_transform(text, key, decrypt=False, options=options)


def hill_decrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    return hill_transform(text, key, decrypt=True, options=options)


def _parse_permutation_key(key: str) -> List[int]:
    if not key or not key.strip():
        raise ValueError("Kunci transposisi tidak boleh kosong")
    stripped = key.strip()
    compact = stripped.replace(" ", "")

    if "," in compact:
        parts = [p for p in compact.split(",") if p]
        try:
            perm = [int(p) for p in parts]
        except ValueError as exc:
            raise ValueError("Permutasi angka kolom harus berupa bilangan bulat yang dipisahkan koma") from exc
        num_cols = len(perm)
        if num_cols < 2:
            raise ValueError("Transposisi membutuhkan minimal 2 kolom")
        if num_cols > 64:
            raise ValueError("Transposisi melebihi batas maksimal 64 kolom/blok")
        if set(perm) != set(range(1, num_cols + 1)):
            raise ValueError(f"Permutasi kolom wajib memuat angka 1..{num_cols} tepat satu kali")
        return perm

    if compact.isdigit() and len(compact) >= 2 and set(int(d) for d in compact) == set(range(1, len(compact) + 1)):
        return [int(d) for d in compact]

    # Arbitrary phrase / word / alphanumeric key (e.g. "aku ganteng" or "ZEBRAS")
    phrase = stripped
    if len(phrase) < 2:
        raise ValueError("Kata kunci transposisi minimal membutuhkan 2 karakter")
    if len(phrase) > 64:
        raise ValueError("Kata kunci transposisi melebihi batas maksimal 64 karakter/blok")
    norm_phrase = phrase.upper()
    ranked = sorted([(ch, idx) for idx, ch in enumerate(norm_phrase)], key=lambda item: (item[0], item[1]))
    perm = [0] * len(norm_phrase)
    for rank, (_, orig_idx) in enumerate(ranked):
        perm[orig_idx] = rank + 1
    return perm


def _resolve_transposition_pad(options: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    opts = options or {}
    pad_mode = str(opts.get("pad_mode") or "pad").strip().lower()
    if pad_mode not in ("pad", "none"):
        pad_mode = "pad"
    raw_pad = str(opts.get("pad_char") or "X")
    pad_char = raw_pad[0] if raw_pad else "X"
    return pad_mode, pad_char


def _resolve_block_size_option(options: Optional[Dict[str, Any]]) -> int:
    if not options:
        return 0
    raw = options.get("block_size", 0)
    try:
        val = int(raw or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("Karakter per blok harus berupa bilangan bulat >= 0") from exc
    return max(0, min(val, 4096))


def block_transposition_encrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    perm = _parse_permutation_key(key)
    pad_mode, pad_char = _resolve_transposition_pad(options)
    custom_bsize = _resolve_block_size_option(options)
    num_blocks = len(perm)

    if not text:
        return ""

    if pad_mode == "none":
        base_len = len(text) // num_blocks
        rem = len(text) % num_blocks
        blocks: List[str] = []
        offset = 0
        for b_idx in range(num_blocks):
            b_len = base_len + (1 if b_idx < rem else 0)
            blocks.append(text[offset:offset + b_len])
            offset += b_len
        return "".join(blocks[p - 1] for p in perm)

    if custom_bsize > 0:
        group_cap = num_blocks * custom_bsize
        working = text
        if len(working) % group_cap != 0:
            working += pad_char * (group_cap - (len(working) % group_cap))
        out_groups: List[str] = []
        for g_start in range(0, len(working), group_cap):
            chunk = working[g_start:g_start + group_cap]
            blocks = [chunk[i * custom_bsize:(i + 1) * custom_bsize] for i in range(num_blocks)]
            out_groups.extend(blocks[p - 1] for p in perm)
        return "".join(out_groups)

    b_size = max(1, math.ceil(len(text) / num_blocks))
    target_len = num_blocks * b_size
    working = text + (pad_char * (target_len - len(text)))
    blocks = [working[i * b_size:(i + 1) * b_size] for i in range(num_blocks)]
    return "".join(blocks[p - 1] for p in perm)


def block_transposition_decrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    perm = _parse_permutation_key(key)
    pad_mode, _ = _resolve_transposition_pad(options)
    custom_bsize = _resolve_block_size_option(options)
    num_blocks = len(perm)

    if not text:
        return ""

    if pad_mode == "none":
        base_len = len(text) // num_blocks
        rem = len(text) % num_blocks
        lengths = [base_len + (1 if i < rem else 0) for i in range(num_blocks)]
        restored = [""] * num_blocks
        offset = 0
        for blk_num in perm:
            b_len = lengths[blk_num - 1]
            restored[blk_num - 1] = text[offset:offset + b_len]
            offset += b_len
        return "".join(restored)

    if custom_bsize > 0:
        group_cap = num_blocks * custom_bsize
        if len(text) % group_cap != 0:
            raise ValueError(
                f"Panjang ciphertext Block Transposition ({len(text)}) harus kelipatan {group_cap} ({num_blocks} blok x {custom_bsize} karakter)"
            )
        out_groups: List[str] = []
        for g_start in range(0, len(text), group_cap):
            chunk = text[g_start:g_start + group_cap]
            restored = [""] * num_blocks
            for pos, blk_num in enumerate(perm):
                restored[blk_num - 1] = chunk[pos * custom_bsize:(pos + 1) * custom_bsize]
            out_groups.extend(restored)
        return "".join(out_groups)

    if len(text) % num_blocks != 0:
        raise ValueError(
            f"Panjang ciphertext Block Transposition ({len(text)}) harus kelipatan jumlah blok ({num_blocks}) pada mode Pad"
        )
    b_size = len(text) // num_blocks
    restored = [""] * num_blocks
    for pos, blk_num in enumerate(perm):
        restored[blk_num - 1] = text[pos * b_size:(pos + 1) * b_size]
    return "".join(restored)


def columnar_transposition_encrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    perm = _parse_permutation_key(key)
    pad_mode, pad_char = _resolve_transposition_pad(options)
    num_cols = len(perm)

    working = text
    if pad_mode == "pad" and len(working) % num_cols != 0:
        working += pad_char * (num_cols - (len(working) % num_cols))

    rows = [working[i:i + num_cols] for i in range(0, len(working), num_cols)]
    inv_perm = [0] * num_cols
    for col_idx, rank in enumerate(perm):
        inv_perm[rank - 1] = col_idx

    out: List[str] = []
    for rank in range(num_cols):
        col_idx = inv_perm[rank]
        for row in rows:
            if col_idx < len(row):
                out.append(row[col_idx])
    return "".join(out)


def columnar_transposition_decrypt(text: str, key: str, options: Optional[Dict[str, Any]] = None) -> str:
    perm = _parse_permutation_key(key)
    pad_mode, _ = _resolve_transposition_pad(options)
    num_cols = len(perm)
    total_len = len(text)

    if pad_mode == "pad" and total_len % num_cols != 0:
        raise ValueError(
            f"Panjang ciphertext Columnar Transposition ({total_len}) harus kelipatan jumlah kolom ({num_cols}) pada mode Regular"
        )

    base_rows = total_len // num_cols
    extra_cols = total_len % num_cols  # 0 when padded; 0..num_cols-1 when irregular

    inv_perm = [0] * num_cols
    for col_idx, rank in enumerate(perm):
        inv_perm[rank - 1] = col_idx

    cols = [""] * num_cols
    offset = 0
    for rank in range(num_cols):
        col_idx = inv_perm[rank]
        col_len = base_rows + (1 if col_idx < extra_cols else 0)
        cols[col_idx] = text[offset:offset + col_len]
        offset += col_len

    max_rows = base_rows + (1 if extra_cols > 0 else 0)
    out: List[str] = []
    for r_idx in range(max_rows):
        for c_idx in range(num_cols):
            if r_idx < len(cols[c_idx]):
                out.append(cols[c_idx][r_idx])
    return "".join(out)


def _rail_pattern(length: int, rails: int, offset: int = 0) -> List[List[int]]:
    if rails < 2 or rails > 128:
        raise ValueError("Rail Fence membutuhkan jumlah rel antara 2 hingga 128")
    period = 2 * (rails - 1)
    start_offset = max(0, min(int(offset), 1024)) % period
    pattern: List[List[int]] = [[] for _ in range(rails)]
    for idx in range(length):
        step = (start_offset + idx) % period
        rail = step if step < rails else period - step
        pattern[rail].append(idx)
    return pattern


def rail_fence_encrypt(text: str, rails: int, offset: int = 0) -> str:
    if rails < 2 or rails > 128:
        raise ValueError("Rail Fence membutuhkan jumlah rel antara 2 hingga 128")
    if len(text) <= 1 or (rails >= len(text) and int(offset or 0) == 0):
        return text
    pattern = _rail_pattern(len(text), rails, offset)
    return "".join(text[idx] for row in pattern for idx in row)


def rail_fence_decrypt(text: str, rails: int, offset: int = 0) -> str:
    if rails < 2 or rails > 128:
        raise ValueError("Rail Fence membutuhkan jumlah rel antara 2 hingga 128")
    length = len(text)
    if length <= 1 or (rails >= length and int(offset or 0) == 0):
        return text
    pattern = _rail_pattern(length, rails, offset)
    flat_indices = [idx for row in pattern for idx in row]
    out = [""] * length
    for pos, orig_idx in enumerate(flat_indices):
        out[orig_idx] = text[pos]
    return "".join(out)


# ==============================================================================
# 3. Modern & Stream Ciphers (XOR, AES-256-GCM, ChaCha20-Poly1305, RSA-OAEP-2048)
# ==============================================================================
def _encode_binary_output(raw: bytes, encoding: str) -> str:
    enc = (encoding or "base64").strip().lower()
    if enc == "hex":
        return raw.hex()
    if enc == "base64url":
        return base64.urlsafe_b64encode(raw).decode("ascii")
    return base64.b64encode(raw).decode("ascii")


def _decode_binary_input(encoded: str, encoding: str, label: str) -> bytes:
    cleaned = (encoded or "").strip()
    enc = (encoding or "base64").strip().lower()
    if enc == "hex":
        try:
            return bytes.fromhex(re.sub(r"\s+", "", cleaned))
        except ValueError as exc:
            raise ValueError(f"Ciphertext {label} bukan format Hexadecimal yang valid") from exc
    if enc == "base64url":
        pad_rem = (-len(cleaned)) % 4
        try:
            return base64.urlsafe_b64decode(cleaned + ("=" * pad_rem))
        except Exception as exc:
            raise ValueError(f"Ciphertext {label} bukan format Base64 URL-Safe yang valid") from exc
    try:
        return base64.b64decode(cleaned, validate=True)
    except Exception as exc:
        raise ValueError(f"Ciphertext {label} bukan format Base64 yang valid") from exc


def _parse_xor_key(key: str, key_format: str = "auto") -> bytes:
    cleaned = key.strip()
    if not cleaned:
        raise ValueError("Kunci XOR tidak boleh kosong")
    fmt = (key_format or "auto").strip().lower()

    if fmt == "hex" or (fmt == "auto" and cleaned.lower().startswith("0x")):
        hex_part = cleaned[2:].strip() if cleaned.lower().startswith("0x") else re.sub(r"\s+", "", cleaned)
        if not hex_part or len(hex_part) % 2 != 0:
            raise ValueError("Kunci XOR hex harus memiliki jumlah digit genap")
        try:
            return bytes.fromhex(hex_part)
        except ValueError as exc:
            raise ValueError("Format kunci XOR hex tidak valid") from exc

    if fmt == "base64":
        try:
            raw = base64.b64decode(cleaned, validate=True)
            if not raw:
                raise ValueError
            return raw
        except Exception as exc:
            raise ValueError("Format kunci XOR Base64 tidak valid") from exc

    return key.encode("utf-8")


def xor_stream_encrypt(plaintext: bytes, key: str, options: Optional[Dict[str, Any]] = None) -> bytes:
    opts = options or {}
    kbytes = _parse_xor_key(key, str(opts.get("key_format") or "auto"))
    klen = len(kbytes)
    xored = bytes(b ^ kbytes[i % klen] for i, b in enumerate(plaintext))
    return _encode_binary_output(xored, str(opts.get("output_encoding") or "base64")).encode("ascii")


def xor_stream_decrypt(ciphertext_str: str, key: str, options: Optional[Dict[str, Any]] = None) -> bytes:
    opts = options or {}
    kbytes = _parse_xor_key(key, str(opts.get("key_format") or "auto"))
    klen = len(kbytes)
    raw = _decode_binary_input(ciphertext_str, str(opts.get("output_encoding") or "base64"), "XOR")
    return bytes(b ^ kbytes[i % klen] for i, b in enumerate(raw))


def _parse_32byte_key(key: str, label: str, key_format: str = "auto") -> bytes:
    cleaned = key.strip()
    if not cleaned:
        raise ValueError(f"Kunci {label} tidak boleh kosong")
    fmt = (key_format or "auto").strip().lower()

    if fmt == "passphrase":
        return hashlib.sha256(key.encode("utf-8")).digest()

    if fmt == "hex":
        if len(cleaned) != 64:
            raise ValueError(f"Kunci {label} mode Hex wajib tepat 64 karakter heksadesimal (32 byte)")
        try:
            return bytes.fromhex(cleaned)
        except ValueError as exc:
            raise ValueError(f"Kunci {label} mengandung karakter non-heksadesimal") from exc

    if fmt == "base64":
        try:
            decoded = base64.b64decode(cleaned, validate=True)
            if len(decoded) == 32:
                return decoded
        except Exception:
            pass
        raise ValueError(f"Kunci {label} mode Base64 wajib menghasilkan tepat 32 byte (44 karakter Base64)")

    # Auto mode: 64-char hex -> 44-char base64 -> SHA-256 passphrase derivation
    if len(cleaned) == 64:
        try:
            return bytes.fromhex(cleaned)
        except ValueError:
            pass
    if len(cleaned) == 44:
        try:
            decoded = base64.b64decode(cleaned, validate=True)
            if len(decoded) == 32:
                return decoded
        except Exception:
            pass
    return hashlib.sha256(key.encode("utf-8")).digest()


def aes_gcm_encrypt(
    plaintext: bytes,
    key: bytes,
    aad: Optional[bytes] = None,
    output_encoding: str = "base64",
) -> bytes:
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad)
    return _encode_binary_output(nonce + ciphertext, output_encoding).encode("ascii")


def aes_gcm_decrypt(
    ciphertext_str: str,
    key: bytes,
    aad: Optional[bytes] = None,
    output_encoding: str = "base64",
) -> bytes:
    data = _decode_binary_input(ciphertext_str, output_encoding, "AES-256-GCM")
    if len(data) < 28:
        raise ValueError("Ciphertext terlalu pendek untuk format AES-256-GCM")
    try:
        return AESGCM(key).decrypt(data[:12], data[12:], aad)
    except Exception as exc:
        raise ValueError("Autentikasi tag AES-256-GCM gagal: kunci/AAD salah atau data rusak") from exc


def chacha20_encrypt(
    plaintext: bytes,
    key: bytes,
    aad: Optional[bytes] = None,
    output_encoding: str = "base64",
) -> bytes:
    nonce = secrets.token_bytes(12)
    ciphertext = ChaCha20Poly1305(key).encrypt(nonce, plaintext, aad)
    return _encode_binary_output(nonce + ciphertext, output_encoding).encode("ascii")


def chacha20_decrypt(
    ciphertext_str: str,
    key: bytes,
    aad: Optional[bytes] = None,
    output_encoding: str = "base64",
) -> bytes:
    data = _decode_binary_input(ciphertext_str, output_encoding, "ChaCha20-Poly1305")
    if len(data) < 28:
        raise ValueError("Ciphertext terlalu pendek untuk format ChaCha20-Poly1305")
    try:
        return ChaCha20Poly1305(key).decrypt(data[:12], data[12:], aad)
    except Exception as exc:
        raise ValueError("Autentikasi tag ChaCha20-Poly1305 gagal: kunci/AAD salah atau data rusak") from exc


def _resolve_rsa_hash(options: Optional[Dict[str, Any]]) -> Tuple[hashes.HashAlgorithm, int, str]:
    opts = options or {}
    algo_name = str(opts.get("hash_algo") or "sha256").strip().lower()
    out_enc = str(opts.get("output_encoding") or "base64").strip().lower()
    if algo_name == "sha1":
        return hashes.SHA1(), RSA_HASH_MAX_BYTES["sha1"], out_enc
    if algo_name == "sha512":
        return hashes.SHA512(), RSA_HASH_MAX_BYTES["sha512"], out_enc
    return hashes.SHA256(), RSA_MAX_PLAINTEXT_BYTES, out_enc


def rsa_oaep_encrypt(plaintext: bytes, key_pem: str, options: Optional[Dict[str, Any]] = None) -> bytes:
    hash_obj, max_bytes, out_enc = _resolve_rsa_hash(options)
    if len(plaintext) > max_bytes:
        raise ValueError(
            f"Ukuran input tahap RSA ({len(plaintext)} byte) melebihi batas RSA-OAEP-2048 ({max_bytes} byte UTF-8)"
        )
    pem_clean = key_pem.strip()
    if not pem_clean:
        raise ValueError("Kunci Public PEM RSA-OAEP tidak boleh kosong")
    try:
        if "PRIVATE KEY" in pem_clean:
            priv = serialization.load_pem_private_key(pem_clean.encode("utf-8"), password=None)
            public_key = priv.public_key()
        else:
            public_key = serialization.load_pem_public_key(pem_clean.encode("utf-8"))
        if not isinstance(public_key, rsa.RSAPublicKey):
            raise ValueError("Kunci PEM harus berupa kunci RSA yang valid")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Format Public Key PEM RSA-2048 tidak valid") from exc
    ciphertext = public_key.encrypt(
        plaintext,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hash_obj),
            algorithm=hash_obj,
            label=None,
        ),
    )
    return _encode_binary_output(ciphertext, out_enc).encode("ascii")


def rsa_oaep_decrypt(ciphertext_str: str, private_key_pem: str, options: Optional[Dict[str, Any]] = None) -> bytes:
    hash_obj, _, out_enc = _resolve_rsa_hash(options)
    pem_clean = private_key_pem.strip()
    if "PRIVATE KEY" not in pem_clean:
        raise ValueError("Dekripsi RSA-OAEP membutuhkan PRIVATE KEY PEM (-----BEGIN PRIVATE KEY-----)")
    data = _decode_binary_input(ciphertext_str, out_enc, "RSA-OAEP")
    try:
        private_key = serialization.load_pem_private_key(pem_clean.encode("utf-8"), password=None)
        if not isinstance(private_key, rsa.RSAPrivateKey):
            raise ValueError("Kunci PEM harus berupa Private Key RSA yang valid")
        return private_key.decrypt(
            data,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hash_obj),
                algorithm=hash_obj,
                label=None,
            ),
        )
    except Exception as exc:
        raise ValueError("Dekripsi RSA-OAEP gagal: Private Key atau OAEP Digest tidak cocok") from exc


# ==============================================================================
# Dispatcher, Key Generator & Pipeline Validator
# ==============================================================================
def execute_algorithm(
    algorithm: str,
    text: str,
    key: str,
    mode: str,
    options: Optional[Dict[str, Any]] = None,
) -> str:
    if algorithm not in ALGORITHMS:
        raise ValueError(f"Algoritma tidak dikenal: {algorithm}")
    if mode not in ("encrypt", "decrypt"):
        raise ValueError("Mode eksekusi harus 'encrypt' atau 'decrypt'")

    opts = options or {}

    if algorithm == "caesar":
        return caesar_transform(text, key, mode, opts)

    if algorithm == "rot13":
        return rot_transform(text, key, mode, opts)

    if algorithm == "atbash":
        return atbash_transform(text, opts)

    if algorithm == "affine":
        return affine_encrypt(text, key, opts) if mode == "encrypt" else affine_decrypt(text, key, opts)

    if algorithm == "vigenere":
        return vigenere_transform(text, key, mode, opts)

    if algorithm == "beaufort":
        return beaufort_transform(text, key, opts)

    if algorithm == "autokey":
        return autokey_transform(text, key, mode, opts)

    if algorithm == "gronsfeld":
        return gronsfeld_transform(text, key, mode, opts)

    if algorithm == "polyalphabetic":
        return polyalphabetic_transform(text, key, mode, opts)

    if algorithm == "playfair":
        return playfair_transform(text, key, mode, opts)

    if algorithm == "hill":
        return hill_transform(text, key, decrypt=(mode == "decrypt"), options=opts)

    if algorithm == "block_transposition":
        return block_transposition_encrypt(text, key, opts) if mode == "encrypt" else block_transposition_decrypt(text, key, opts)

    if algorithm == "columnar_transposition":
        return columnar_transposition_encrypt(text, key, opts) if mode == "encrypt" else columnar_transposition_decrypt(text, key, opts)

    if algorithm == "rail_fence":
        if not key.strip():
            raise ValueError("Jumlah rel Rail Fence tidak boleh kosong")
        try:
            rails = int(key.strip())
        except ValueError as exc:
            raise ValueError("Kunci Rail Fence harus berupa bilangan bulat >= 2") from exc
        raw_off = opts.get("offset", 0)
        try:
            offset = max(0, int(raw_off or 0))
        except (TypeError, ValueError) as exc:
            raise ValueError("Offset Rail Fence harus berupa bilangan bulat >= 0") from exc
        return rail_fence_encrypt(text, rails, offset) if mode == "encrypt" else rail_fence_decrypt(text, rails, offset)

    if algorithm == "xor_stream":
        if mode == "encrypt":
            return xor_stream_encrypt(text.encode("utf-8"), key, opts).decode("ascii")
        return xor_stream_decrypt(text, key, opts).decode("utf-8")

    if algorithm == "aes_gcm":
        key_bytes = _parse_32byte_key(key, "AES-256-GCM", str(opts.get("key_format") or "auto"))
        aad_str = str(opts.get("aad") or "")
        aad_bytes = aad_str.encode("utf-8") if aad_str else None
        out_enc = str(opts.get("output_encoding") or "base64")
        if mode == "encrypt":
            return aes_gcm_encrypt(text.encode("utf-8"), key_bytes, aad_bytes, out_enc).decode("ascii")
        return aes_gcm_decrypt(text, key_bytes, aad_bytes, out_enc).decode("utf-8")

    if algorithm == "chacha20_poly1305":
        key_bytes = _parse_32byte_key(key, "ChaCha20-Poly1305", str(opts.get("key_format") or "auto"))
        aad_str = str(opts.get("aad") or "")
        aad_bytes = aad_str.encode("utf-8") if aad_str else None
        out_enc = str(opts.get("output_encoding") or "base64")
        if mode == "encrypt":
            return chacha20_encrypt(text.encode("utf-8"), key_bytes, aad_bytes, out_enc).decode("ascii")
        return chacha20_decrypt(text, key_bytes, aad_bytes, out_enc).decode("utf-8")

    if algorithm == "rsa_oaep":
        if mode == "encrypt":
            return rsa_oaep_encrypt(text.encode("utf-8"), key, opts).decode("ascii")
        return rsa_oaep_decrypt(text, key, opts).decode("utf-8")

    raise ValueError(f"Algoritma {algorithm} belum tersedia")


def generate_key_for_algorithm(
    algorithm: str,
    options: Optional[Dict[str, Any]] = None,
) -> Union[str, Dict[str, str]]:
    opts = options or {}

    if algorithm == "caesar":
        try:
            alpha, _, _, _ = _normalize_sub_options(opts)
            m_len = len(alpha)
        except ValueError:
            m_len = 26
        max_s = max(1, m_len - 1)
        candidates = [n for n in range(-max_s, max_s + 1) if n % m_len != 0] or [1]
        return str(secrets.choice(candidates))

    if algorithm in ("rot13", "atbash"):
        return "AUTO"

    if algorithm == "affine":
        try:
            alpha, _, _, _ = _normalize_sub_options(opts)
            m_len = len(alpha)
        except ValueError:
            m_len = 26
        coprimes = [n for n in range(1, m_len) if math.gcd(n, m_len) == 1 and n != 1] or [1]
        a_val = secrets.choice(coprimes)
        b_val = secrets.randbelow(max(1, m_len - 1)) + 1 if m_len > 1 else 0
        return f"{a_val},{b_val}"

    if algorithm in ("vigenere", "beaufort", "autokey"):
        try:
            alpha, _, case_st, _ = _normalize_sub_options(opts)
        except ValueError:
            alpha, case_st = DEFAULT_ALPHA_LOWER, "maintain"
        pool = [c for c in alpha if not c.isspace()] or list(alpha)
        length = secrets.randbelow(7) + 6
        picked = "".join(secrets.choice(pool) for _ in range(length))
        return picked if case_st == "strict" else picked.upper()

    if algorithm == "gronsfeld":
        length = secrets.randbelow(5) + 5
        return "".join(str(secrets.randbelow(9) + 1) for _ in range(length))

    if algorithm == "polyalphabetic":
        try:
            alpha, _, case_st, _ = _normalize_sub_options(opts)
        except ValueError:
            alpha, case_st = DEFAULT_ALPHA_LOWER, "maintain"
        num_tables = secrets.randbelow(2) + 3
        tables: List[str] = []
        base = list(alpha if case_st == "strict" else alpha.upper())
        for _ in range(num_tables):
            shuffled = base.copy()
            for idx in range(len(shuffled) - 1, 0, -1):
                swap_idx = secrets.randbelow(idx + 1)
                shuffled[idx], shuffled[swap_idx] = shuffled[swap_idx], shuffled[idx]
            tables.append("".join(shuffled))
        return "\n".join(tables)

    if algorithm == "playfair":
        grid_mode = str(opts.get("grid_mode") or "5x5").strip().lower()
        if grid_mode == "6x6":
            pool = string.ascii_uppercase + string.digits
        else:
            rep_from = str(opts.get("replace_from") or "J").strip().upper()[:1] or "J"
            pool = string.ascii_uppercase.replace(rep_from, "")
        length = secrets.randbelow(5) + 6
        return "".join(secrets.choice(pool) for _ in range(length))

    if algorithm == "hill":
        try:
            alpha, _, _, _ = _normalize_sub_options({**opts, "case_strategy": "ignore"})
            m_len = len(alpha)
        except ValueError:
            m_len = 26
        mat_sz = 3 if str(opts.get("matrix_size") or "2x2").strip() == "3x3" else 2
        count = mat_sz * mat_sz
        for _ in range(500):
            vals = [secrets.randbelow(max(2, m_len - 1)) + 1 for _ in range(count)]
            mat = [vals[i * mat_sz:(i + 1) * mat_sz] for i in range(mat_sz)]
            det, _ = _hill_det_and_adj(mat, m_len)
            if math.gcd(det, m_len) == 1:
                return ",".join(str(v) for v in vals)
        return "1,0,0,1" if mat_sz == 2 else "1,0,0,0,1,0,0,0,1"

    if algorithm in ("block_transposition", "columnar_transposition"):
        num_cols = secrets.randbelow(4) + 4
        perm = list(range(1, num_cols + 1))
        for idx in range(len(perm) - 1, 0, -1):
            swap_idx = secrets.randbelow(idx + 1)
            perm[idx], perm[swap_idx] = perm[swap_idx], perm[idx]
        return ",".join(str(x) for x in perm)

    if algorithm == "rail_fence":
        return str(secrets.randbelow(5) + 3)

    if algorithm == "xor_stream":
        fmt = str(opts.get("key_format") or "auto").strip().lower()
        if fmt == "base64":
            return base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        if fmt == "utf8":
            chars = string.ascii_letters + string.digits
            return "".join(secrets.choice(chars) for _ in range(16))
        if fmt == "hex":
            return secrets.token_hex(16)
        return "0x" + secrets.token_hex(16)

    if algorithm in ("aes_gcm", "chacha20_poly1305"):
        fmt = str(opts.get("key_format") or "auto").strip().lower()
        if fmt == "base64":
            return base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        if fmt == "passphrase":
            words = string.ascii_letters + string.digits + "-_"
            return "".join(secrets.choice(words) for _ in range(24))
        return secrets.token_bytes(32).hex()

    if algorithm == "rsa_oaep":
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("ascii")
        public_pem = public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("ascii")
        return {
            "private_key": private_pem,
            "public_key": public_pem,
        }

    raise ValueError(f"Generator kunci untuk algoritma '{algorithm}' tidak tersedia")


def _classic_stage_supports_encoded_output(stage: PipelineStage, encoding: str) -> bool:
    """
    Mengecek apakah cipher klasik dikonfigurasi secara eksplisit agar aman mengenkripsi/mendekripsi
    seluruh karakter hasil encoding modern (Base64, Base64URL, atau Hex) secara lossless.
    """
    enc = (encoding or "base64").strip().lower()
    opts = stage.options or {}
    algo = stage.algorithm

    # Transposition tanpa padding hanya menukar posisi karakter tanpa merusak simbol Base64/Hex
    if algo == "rail_fence":
        return True
    if algo in ("block_transposition", "columnar_transposition"):
        return str(opts.get("pad_mode") or "pad").strip().lower() == "none"

    if algo in ("caesar", "rot13", "atbash", "affine", "vigenere", "beaufort", "autokey", "gronsfeld", "polyalphabetic"):
        foreign = str(opts.get("foreign_chars") or "include").strip().lower()
        if foreign == "ignore":
            return False
        try:
            alphabet, _, case_st, _ = _normalize_sub_options(opts)
        except ValueError:
            return False

        if enc == "hex":
            req_hex = set("0123456789abcdef")
            alpha_set = set(alphabet) if case_st != "strict" else {c.lower() for c in alphabet}
            return req_hex.issubset(alpha_set)

        if case_st != "strict":
            return False
        req_b64 = (
            set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_=")
            if enc == "base64url"
            else set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
        )
        return req_b64.issubset(set(alphabet))

    return False


def validate_pipeline_compatibility(stages: List[PipelineStage]) -> Optional[Tuple[int, str]]:
    seen_encoded: Optional[Tuple[str, str]] = None
    for idx, stage in enumerate(stages):
        if stage.algorithm not in ALGORITHMS:
            return idx, f"Tahap {idx + 1} memakai algoritma yang tidak dikenal: '{stage.algorithm}'"
        if seen_encoded and stage.algorithm in CLASSIC_ALGORITHMS:
            prev_algo, prev_enc = seen_encoded
            if not _classic_stage_supports_encoded_output(stage, prev_enc):
                prev_label = ALGORITHMS[prev_algo].label
                curr_label = ALGORITHMS[stage.algorithm].label
                enc_label = "Hex" if prev_enc == "hex" else "Base64"
                return (
                    idx,
                    f"Tahap {idx + 1} ({curr_label}) tidak kompatibel setelah {prev_label}: "
                    f"output {enc_label} mengandung angka/simbol di luar alfabet klasik default "
                    "(ubah Alphabet ke preset Base64 + Case Strategy: Strict, atau gunakan Transposisi Tanpa Padding).",
                )
        if stage.algorithm in BASE64_PRODUCERS:
            out_enc = str((stage.options or {}).get("output_encoding") or "base64").strip().lower()
            seen_encoded = (stage.algorithm, out_enc)
    return None


def execute_pipeline(text: str, mode: str, stages: List[PipelineStage]) -> PipelineResult:
    if mode not in ("encrypt", "decrypt"):
        raise ValueError("Mode pipeline harus 'encrypt' atau 'decrypt'")
    if not stages:
        raw_bytes = text.encode("utf-8")
        return PipelineResult(
            result=text,
            result_bytes=raw_bytes,
            trace=[text],
            trace_steps=[
                {
                    "step": 0,
                    "stage_number": 0,
                    "algorithm": "input",
                    "label": "Input Awal",
                    "output": text,
                    "byte_length": len(raw_bytes),
                }
            ],
        )

    compat_error = validate_pipeline_compatibility(stages)
    if compat_error is not None:
        stage_idx, msg = compat_error
        raise PipelineCompatibilityError(stage_idx, msg)

    indexed_stages = list(enumerate(stages))
    execution_plan = indexed_stages if mode == "encrypt" else list(reversed(indexed_stages))

    current = text
    trace: List[str] = [current]
    trace_steps: List[Dict[str, Any]] = [
        {
            "step": 0,
            "stage_number": 0,
            "algorithm": "input",
            "label": "Plaintext Awal" if mode == "encrypt" else "Ciphertext Awal",
            "output": current,
            "byte_length": len(current.encode("utf-8")),
        }
    ]

    for exec_step, (orig_idx, stage) in enumerate(execution_plan, start=1):
        algo_label = ALGORITHMS[stage.algorithm].label
        try:
            current = execute_algorithm(stage.algorithm, current, stage.key, mode, stage.options)
        except ValueError as exc:
            raise PipelineCompatibilityError(
                orig_idx,
                f"Tahap {orig_idx + 1} ({algo_label}): {exc}",
            ) from exc
        trace.append(current)
        trace_steps.append(
            {
                "step": exec_step,
                "stage_number": orig_idx + 1,
                "algorithm": stage.algorithm,
                "label": algo_label,
                "output": current,
                "byte_length": len(current.encode("utf-8")),
            }
        )

    return PipelineResult(
        result=current,
        result_bytes=current.encode("utf-8"),
        trace=trace,
        trace_steps=trace_steps,
    )


PRESET_PIPELINES: List[PresetPipeline] = [
    PresetPipeline(
        id="kisi_kisi",
        name="Kisi-Kisi Kripto (5 Tahap)",
        description="Caesar -> Polyalphabetic -> Block Transposition -> Rail Fence -> Gronsfeld",
        stages=[
            PipelineStage(algorithm="caesar", key=""),
            PipelineStage(algorithm="polyalphabetic", key=""),
            PipelineStage(algorithm="block_transposition", key=""),
            PipelineStage(algorithm="rail_fence", key=""),
            PipelineStage(algorithm="gronsfeld", key=""),
        ],
    ),
    PresetPipeline(
        id="classic_triple",
        name="Klasik 3-Tahap (Substitusi + Transposisi)",
        description="Vigenere -> Columnar Transposition -> Affine",
        stages=[
            PipelineStage(algorithm="vigenere", key=""),
            PipelineStage(algorithm="columnar_transposition", key=""),
            PipelineStage(algorithm="affine", key=""),
        ],
    ),
    PresetPipeline(
        id="hybrid_classic_modern",
        name="Hybrid Klasik + AES-256-GCM",
        description="Playfair -> Block Transposition -> AES-256-GCM",
        stages=[
            PipelineStage(algorithm="playfair", key=""),
            PipelineStage(algorithm="block_transposition", key=""),
            PipelineStage(algorithm="aes_gcm", key=""),
        ],
    ),
    PresetPipeline(
        id="double_aead_modern",
        name="Modern Layered AEAD (AES + ChaCha20)",
        description="Autokey -> AES-256-GCM -> ChaCha20-Poly1305",
        stages=[
            PipelineStage(algorithm="autokey", key=""),
            PipelineStage(algorithm="aes_gcm", key=""),
            PipelineStage(algorithm="chacha20_poly1305", key=""),
        ],
    ),
    PresetPipeline(
        id="rsa_only",
        name="RSA-OAEP-2048 Asimetris",
        description="Enkripsi Public Key & dekripsi Private Key RSA 2048-bit OAEP SHA-256",
        stages=[
            PipelineStage(algorithm="rsa_oaep", key=""),
        ],
    ),
]


def get_crypto_config() -> Dict[str, Any]:
    return {
        "algorithms": [
            {
                "id": info.id,
                "label": info.label,
                "category": info.category,
                "description": info.description,
                "key_placeholder": info.key_placeholder,
                "key_hint": info.key_hint,
                "key_type": info.key_type,
                "produces_base64": info.produces_base64,
                "is_modern": info.is_modern,
                "key_required": info.key_required,
                "multiline_key": info.multiline_key,
                "default_options": dict(info.default_options),
                "option_fields": list(info.option_fields),
            }
            for info in ALGORITHMS.values()
        ],
        "alphabet_presets": list(ALPHABET_PRESETS),
        "presets": [
            {
                "id": preset.id,
                "name": preset.name,
                "description": preset.description,
                "stages": [
                    {"algorithm": s.algorithm, "key": s.key, "options": dict(s.options)}
                    for s in preset.stages
                ],
            }
            for preset in PRESET_PIPELINES
        ],
        "rsa_max_plaintext_bytes": RSA_MAX_PLAINTEXT_BYTES,
        "rsa_hash_max_bytes": dict(RSA_HASH_MAX_BYTES),
    }
