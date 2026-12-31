"""The scripts of the Universal Shaping Engine, and the syllable component of each of their characters."""

import gzip
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Unicode name, OpenType tag, then "joins" when letters join as in Arabic and "rtl" when they run right to left.
SCRIPTS = [line.split() for line in """
Sinhala sinh
Tibetan tibt
Javanese java
Balinese bali
Sundanese sund
Cham cham
Tai_Tham lana
Limbu limb
Buginese bugi
Batak batk
Meetei_Mayek mtei
Lepcha lepc
Saurashtra saur
Chakma cakm
Grantha gran
Tirhuta tirh
Newa newa
Kaithi kthi
Sharada shrd
Brahmi brah
Modi modi
Tagalog tglg
Hanunoo hano
Buhid buhd
Tagbanwa tagb
Rejang rjng
Kayah_Li kali
Syloti_Nagri sylo
Khojki khoj
Khudawadi sind
Mahajani mahj
Takri takr
Siddham sidd
Multani mult
Dogra dogr
Ahom ahom
Kawi kawi
Soyombo soyo
Zanabazar_Square zanb
Marchen marc
Bhaiksuki bhks
Masaram_Gondi gonm
Gunjala_Gondi gong
Nandinagari nand
Dives_Akuru diak
Makasar maka
Tulu_Tigalari tutg
Gurung_Khema gukh
Mongolian mong joins
Phags_Pa phag joins
Nko nko joins rtl
Adlam adlm joins rtl
Hanifi_Rohingya rohg joins rtl
Mandaic mand joins rtl
Manichaean mani joins rtl
Psalter_Pahlavi phlp joins rtl
Sogdian sogd joins rtl
Chorasmian chrs joins rtl
Old_Uyghur ougr joins rtl
Kharoshthi khar rtl
""".strip().splitlines()]
CHECKSUMS = {
    "IndicSyllabicCategory": "636691ace687eed883bfb34dc2f5f27833b323bf0c078eec63ee66cbca3bfc85",
    "IndicPositionalCategory": "59639508464202ec90a7d9e08a08cfbc377ea4536135c418bfdfc0f15db1ac3d",
}
NAMES = [s[0] for s in SCRIPTS]

# Numbered as in src/universal.yugo. Letters after a component give its place around the letter.
COMPONENTS = dict(
    O=0, B=1, N=4, GB=5, CGJ=6, SUB=11, H=12, HN=13, ZWNJ=14, WJ=16, R=18, CS=43, IS=44, Sk=48, HVM=53, RK=56,
    FAbv=24, FBlw=25, FPst=26, MAbv=27, MBlw=28, MPst=29, MPre=30, CMAbv=31, CMBlw=32, VAbv=33, VBlw=34, VPst=35, VPre=22,
    VMAbv=37, VMBlw=38, VMPst=39, VMPre=23, SMAbv=41, SMBlw=42, FMAbv=45, FMBlw=46, FMPst=47)


def ranges(source, field=1):
    for line in source.splitlines():
        fields = [x.strip() for x in line.partition("#")[0].split(";")]
        if len(fields) > field:
            lo, _, hi = fields[0].partition("..")
            for cp in range(int(lo, 16), int(hi or lo, 16) + 1):
                yield cp, fields[field]


def place(kind, side):
    if side in ("Top", "Top_And_Right", "Top_And_Bottom", "Top_And_Bottom_And_Right") and (kind == "V" or side == "Top"):
        return "Abv"
    if side in ("Bottom", "Overstruck", "Bottom_And_Right", "Bottom_And_Left"):
        return "Blw"
    if side in ("Right", "Not_Applicable"):
        return "Pst"
    return "Pre"


def component(cp, kind, side, joining, ignorable, category):
    letter = category == "Lo"
    if kind == "Joiner" or ignorable and category in ("Mc", "Me", "Mn"):
        return "CGJ"
    if kind == "Consonant_Placeholder":
        return "GB"
    if (kind in ("Number", "Consonant", "Consonant_Head_Letter", "Tone_Letter", "Vowel_Independent") or joining in ("C", "D", "L", "R") or
            letter and kind in ("Avagraha", "Bindu", "Consonant_Final", "Consonant_Medial", "Consonant_Subjoined", "Vowel", "Vowel_Dependent")):
        return "B"
    if ignorable and kind == "Other" or category == "Cn":
        return "WJ"
    if cp in (0x0DCA, 0x1A60):
        return "HVM" if cp == 0x0DCA else "Sk"
    if kind in ("Brahmi_Joining_Number", "Number_Joiner", "Virama", "Invisible_Stacker", "Non_Joiner", "Reordering_Killer",
                "Consonant_With_Stacker", "Consonant_Subjoined", "Consonant_Preceding_Repha", "Consonant_Prefixed"):
        return {"Brahmi_Joining_Number": "N", "Number_Joiner": "HN", "Virama": "H", "Invisible_Stacker": "IS", "Non_Joiner": "ZWNJ",
                "Reordering_Killer": "RK", "Consonant_With_Stacker": "CS", "Consonant_Subjoined": "SUB"}.get(kind, "R")
    group = {"Consonant_Final": "F", "Consonant_Succeeding_Repha": "F", "Syllable_Modifier": "FM", "Consonant_Medial": "M",
             "Consonant_Initial_Postfixed": "M", "Nukta": "CM", "Gemination_Mark": "CM", "Consonant_Killer": "CM", "Symbol_Modifier": "SM",
             "Pure_Killer": "V", "Vowel": "V", "Vowel_Dependent": "V", "Tone_Mark": "VM", "Cantillation_Mark": "VM",
             "Register_Shifter": "VM", "Visarga": "VM", "Bindu": "VM"}.get(kind)
    return group + place(group, side) if group else "O"


def components(sources):
    kinds, sides = {}, {}
    for name, found in (("IndicSyllabicCategory", kinds), ("IndicPositionalCategory", sides)):
        # Microsoft's file changes and completes the values from Unicode.
        extra = gzip.decompress((ROOT / f"data/universal/{name}-Additional.txt.gz").read_bytes())
        if hashlib.sha256(extra).hexdigest() != CHECKSUMS[name]:
            raise ValueError(name)
        found.update(ranges(sources[name + ".txt"]))
        found.update(ranges(extra.decode()))
    kinds = {c: "Syllable_Modifier" if k == "Consonant_Final_Modifier" else k for c, k in kinds.items()}
    kinds.update({c: "Vowel_Dependent" for c in (0xF18, 0xF19, 0xF3E, 0xF3F)})
    sides = {c: "Not_Applicable" if s == "NA" else s for c, s in sides.items()} | {c: "Top" for c in (0x11302, 0x11303, 0x114C1)}
    joining = dict(ranges(sources["ArabicShaping.txt"], 2))
    ignorable = {c for c, k in ranges(sources["DerivedCoreProperties.txt"]) if k == "Default_Ignorable_Code_Point"}
    category = {int(line.split(";")[0], 16): line.split(";")[2] for line in sources["UnicodeData.txt"].splitlines()}
    return {cp: COMPONENTS[component(cp, kinds.get(cp, "Other"), sides.get(cp, "Not_Applicable"), joining.get(cp), cp in ignorable, category[cp])]
            for cp, script in ranges(sources["Scripts.txt"]) if script in NAMES}
