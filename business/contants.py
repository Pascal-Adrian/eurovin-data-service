import re

EU_COUNTRY_CODES = {
    "AT",
    "BE",
    "BG",
    "HR",
    "CY",
    "CZ",
    "DK",
    "EE",
    "FI",
    "FR",
    "DE",
    "GR",
    "HU",
    "IE",
    "IT",
    "LV",
    "LT",
    "LU",
    "MT",
    "NL",
    "PL",
    "PT",
    "RO",
    "SK",
    "SI",
    "ES",
    "SE",
}

VAT_PATTERN = re.compile(
    r"^("
    r"ATU\d{8}|"
    r"BE[01]\d{9}|"
    r"BG\d{9,10}|"
    r"HR\d{11}|"
    r"CY\d{8}[A-Z]|"
    r"CZ\d{8,10}|"
    r"DK\d{8}|"
    r"EE\d{9}|"
    r"FI\d{8}|"
    r"FR[A-Z0-9]{2}\d{9}|"
    r"DE\d{9}|"
    r"EL\d{9}|"  # Greece uses EL prefix for VAT
    r"HU\d{8}|"
    r"IE\d{7}[A-Z]{1,2}|"
    r"IT\d{11}|"
    r"LV\d{11}|"
    r"LT(\d{9}|\d{12})|"
    r"LU\d{8}|"
    r"MT\d{8}|"
    r"NL\d{9}B\d{2}|"
    r"PL\d{10}|"
    r"PT\d{9}|"
    r"RO\d{2,10}|"
    r"SK\d{10}|"
    r"SI\d{8}|"
    r"ES[A-Z0-9]\d{7}[A-Z0-9]|"
    r"SE\d{12}"
    r")$"
)

PHONE_PATTERN = re.compile(r"^\+[1-9]\d{6,14}$")
