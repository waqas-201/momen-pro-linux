"""Dhikr routines, Darood/Qur'an/Prayer presets, Quranic reflections, and username validation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from momen_pro.models import Fiqh


@dataclass(frozen=True)
class DhikrSubItem:
    """Single authentic Sunnah dhikr item within a DhikrCategory."""

    id: str
    name: str
    arabic_snippet: str
    hadith_note: str


@dataclass(frozen=True)
class DhikrCategory:
    """Time-of-day category grouping authentic Prophetic adhkar."""

    id: str
    title: str
    arabic_title: str
    time_label: str
    description: str
    items: tuple[DhikrSubItem, ...]


@dataclass(frozen=True)
class RoutineStation:
    """Onboarding routine station card shown in RemembranceStep."""

    id: str
    title: str
    subtitle: str


@dataclass(frozen=True)
class PrayerTargetOption:
    """Selectable daily prayer target option in PrayersStep."""

    target: int
    label: str
    sublabel: str
    count_key: str


@dataclass(frozen=True)
class FiqhOption:
    """Selectable jurisprudential school option in PrayerSettingsStep."""

    key: Fiqh
    label: str
    arabic: str
    timing_note: str


@dataclass(frozen=True)
class QuranicReflectionData:
    """Quranic verse reflection displayed above Splash and Flow Steps."""

    key: str
    arabic_text: str
    reference: str
    translation: str


DHIKR_CATEGORIES: tuple[DhikrCategory, ...] = (
    DhikrCategory(
        id="waking_up",
        title="Waking Up",
        arabic_title="أذكار الاستيقاظ",
        time_label="Dawn / Awakening",
        description="Gratitude for life restored upon opening the eyes.",
        items=(
            DhikrSubItem(
                id="waking_praise",
                name="Waking praise (Life after death)",
                arabic_snippet="الْحَمْدُ لِلَّهِ الَّذِي أَحْيَانَا بَعْدَ مَا أَمَاتَنَا",
                hadith_note="Sunnah upon opening the eyes (Sahih al-Bukhari)",
            ),
            DhikrSubItem(
                id="waking_night",
                name="Night awakening & Tawhid",
                arabic_snippet="لَا إِلَهَ إِلَّا اللهُ وَحْدَهُ لَا شَرِيكَ لَهُ",
                hadith_note="Whoever wakes at night and recites this, prayers are answered (Bukhari)",
            ),
        ),
    ),
    DhikrCategory(
        id="morning",
        title="Morning Remembrance",
        arabic_title="أذكار الصباح",
        time_label="Fajr to Sunrise",
        description="Complete spiritual shield, forgiveness, and barakah for the day ahead.",
        items=(
            DhikrSubItem(
                id="morning_ayat_quls",
                name="Ayat al-Kursi & 3 Quls (3x)",
                arabic_snippet="آيَةُ الْكُرْسِيِّ وَالْمُعَوِّذَاتُ (ثَلَاثًا)",
                hadith_note="Protects from all evil until evening (Sunan Abu Dawud & Tirmidhi)",
            ),
            DhikrSubItem(
                id="morning_sayyid_istighfar",
                name="Sayyid al-Istighfar (Master of Forgiveness)",
                arabic_snippet="اللَّهُمَّ أَنْتَ رَبِّي لَا إِلَهَ إِلَّا أَنْتَ خَلَقْتَنِي",
                hadith_note="Whoever recites with conviction and dies that day enters Paradise (Bukhari)",
            ),
            DhikrSubItem(
                id="morning_asbahna",
                name="Asbahna wa Asbahal-Mulk",
                arabic_snippet="أَصْبَحْنَا وَأَصْبَحَ الْمُلْكُ لِلَّهِ رَبِّ الْعَالَمِينَ",
                hadith_note="Affirming sovereignty, guidance, and refuge at dawn (Sahih Muslim)",
            ),
            DhikrSubItem(
                id="morning_subhanallah_100",
                name="SubhanAllahi wa bihamdihi (100x)",
                arabic_snippet="سُبْحَانَ اللَّهِ وَبِحَمْدِهِ (مِائَةَ مَرَّةٍ)",
                hadith_note="Sins forgiven even if like the foam of the sea (Sahih al-Bukhari)",
            ),
        ),
    ),
    DhikrCategory(
        id="after_prayer",
        title="After Obligatory Prayer",
        arabic_title="أذكار بعد الصلاة",
        time_label="After each of the 5 Prayers",
        description="The authentic Prophetic remembrances directly following fard prayer.",
        items=(
            DhikrSubItem(
                id="prayer_istighfar_salam",
                name="Istighfar (3x) & Salam",
                arabic_snippet="أَسْتَغْفِرُ اللَّهَ (٣) · اللَّهُمَّ أَنْتَ السَّلَامُ",
                hadith_note="Astaghfirullah (3x) and “Allahumma Antas-Salam...” (Sahih Muslim)",
            ),
            DhikrSubItem(
                id="prayer_ayat_kursi",
                name="Ayat al-Kursi after Fard",
                arabic_snippet="آيَةُ الْكُرْسِيِّ دُبُرَ كُلِّ صَلَاةٍ مَكْتُوبَةٍ",
                hadith_note="Nothing prevents entry into Paradise upon death (Sunan an-Nasa’i)",
            ),
            DhikrSubItem(
                id="prayer_tasbih_fatimah",
                name="Tasbih of Fatimah (33x, 33x, 33x)",
                arabic_snippet="٣٣ سُبْحَانَ اللَّهِ · ٣٣ الْحَمْدُ لِلَّهِ · ٣٣ اللَّهُ أَكْبَرُ",
                hadith_note="33x SubhanAllah, 33x Alhamdulillah, 33x Allahu Akbar (Sahih Muslim)",
            ),
            DhikrSubItem(
                id="prayer_tawhid_seal",
                name="Tawhid Seal of the 100th",
                arabic_snippet="لَا إِلَهَ إِلَّا اللَّهُ وَحْدَهُ لَا شَرِيكَ لَهُ",
                hadith_note="Completes the 100 remembrances; forgives all transgressions (Muslim)",
            ),
        ),
    ),
    DhikrCategory(
        id="evening",
        title="Evening Remembrance",
        arabic_title="أذكار المساء",
        time_label="‘Asr to Sunset",
        description="A fortress of protection as night begins to descend upon the earth.",
        items=(
            DhikrSubItem(
                id="evening_ayat_quls",
                name="Ayat al-Kursi & 3 Quls (3x)",
                arabic_snippet="آيَةُ الْكُرْسِيِّ وَالْمُعَوِّذَاتُ (ثَلَاثًا)",
                hadith_note="Shields from nightfall until morning (Tirmidhi & Abu Dawud)",
            ),
            DhikrSubItem(
                id="evening_sayyid_istighfar",
                name="Sayyid al-Istighfar at Dusk",
                arabic_snippet="اللَّهُمَّ أَنْتَ رَبِّي لَا إِلَهَ إِلَّا أَنْتَ خَلَقْتَنِي",
                hadith_note="The master supplication for forgiveness entering the night (Bukhari)",
            ),
            DhikrSubItem(
                id="evening_amsayna",
                name="Amsayna wa Amsal-Mulk",
                arabic_snippet="أَمْسَيْنَا وَأَمْسَى الْمُلْكُ لِلَّهِ رَبِّ الْعَالَمِينَ",
                hadith_note="Surrendering into the night under Allah’s kingdom (Sahih Muslim)",
            ),
            DhikrSubItem(
                id="evening_refuge",
                name="Protection Du’as (3x)",
                arabic_snippet="بِسْمِ اللَّهِ الَّذِي لَا يَضُرُّ مَعَ اسْمِهِ شَيْءٌ",
                hadith_note="Bismillahilladhi la yadurru... & A‘udhu bi kalimatillah (Tirmidhi)",
            ),
        ),
    ),
    DhikrCategory(
        id="before_sleep",
        title="Before Sleep",
        arabic_title="أذكار النوم",
        time_label="Night / Bedtime",
        description="Entrusting the soul into Allah’s care before the minor death of sleep.",
        items=(
            DhikrSubItem(
                id="sleep_3quls_wipe",
                name="3 Quls cupped & wiped (3x)",
                arabic_snippet="النَّفْثُ فِي الْكَفَّيْنِ بِالْمُعَوِّذَاتِ وَمَسْحُ الْجَسَدِ",
                hadith_note="Blow into cupped hands, recite 3 Quls, and wipe body 3x (Bukhari)",
            ),
            DhikrSubItem(
                id="sleep_ayat_baqarah",
                name="Ayat al-Kursi & Baqarah end",
                arabic_snippet="آيَةُ الْكُرْسِيِّ وَخَوَاتِيمُ سُورَةِ الْبَقَرَةِ",
                hadith_note="Angel guardian stays over you; sufficient against all harm (Bukhari)",
            ),
            DhikrSubItem(
                id="sleep_surrender",
                name="Surrendering Du’a (Bismika Rabbi)",
                arabic_snippet="بِاسْمِكَ رَبِّي وَضَعْتُ جَنْبِي وَبِكَ أَرْفَعُهُ",
                hadith_note="“In Your Name my Lord I lie down and by You I rise...” (Bukhari & Muslim)",
            ),
            DhikrSubItem(
                id="sleep_final_dua",
                name="Final Sleep Du’a",
                arabic_snippet="بِاسْمِكَ اللَّهُمَّ أَمُوتُ وَأَحْيَا",
                hadith_note="“In Your Name, O Allah, I die and I live” (Sahih al-Bukhari)",
            ),
        ),
    ),
)

DHIKR_LABELS: dict[str, str] = {
    "waking_praise": "Waking Praise",
    "waking_night": "Night Tawhid",
    "morning_ayat_quls": "Morning Quls",
    "morning_sayyid_istighfar": "Morning Istighfar",
    "morning_asbahna": "Asbahna",
    "morning_subhanallah_100": "SubhanAllah 100x",
    "prayer_istighfar_salam": "Prayer Istighfar",
    "prayer_ayat_kursi": "Prayer Kursi",
    "prayer_tasbih_fatimah": "Tasbih Fatimah",
    "prayer_tawhid_seal": "Tawhid Seal",
    "evening_ayat_quls": "Evening Quls",
    "evening_sayyid_istighfar": "Evening Istighfar",
    "evening_amsayna": "Amsayna",
    "evening_refuge": "Evening Refuge",
    "sleep_3quls_wipe": "Sleep Quls",
    "sleep_ayat_baqarah": "Sleep Kursi & Baqarah",
    "sleep_surrender": "Surrender Du’a",
    "sleep_final_dua": "Sleep Du’a",
}

ALL_DHIKR_ITEM_IDS: tuple[str, ...] = tuple(
    item.id for cat in DHIKR_CATEGORIES for item in cat.items
)

DEFAULT_SELECTED_DHIKR: tuple[str, ...] = (
    "morning_ayat_quls",
    "morning_sayyid_istighfar",
    "evening_ayat_quls",
    "evening_sayyid_istighfar",
)

ROUTINE_STATIONS: tuple[RoutineStation, ...] = (
    RoutineStation(
        id="Morning azkar",
        title="Morning Adhkar",
        subtitle="From Fajr until sunrise",
    ),
    RoutineStation(
        id="Evening azkar",
        title="Evening Adhkar",
        subtitle="From Asr until Maghrib",
    ),
    RoutineStation(
        id="After prayer",
        title="After Salah",
        subtitle="SubhanAllah, Alhamdulillah, Allahu Akbar",
    ),
    RoutineStation(
        id="Daily Istighfar",
        title="Daily Istighfar",
        subtitle="Astaghfirullah for heart and soul",
    ),
)

ROUTINE_SHORT_LABELS: dict[str, str] = {
    "Morning azkar": "Morning",
    "Evening azkar": "Evening",
    "After prayer": "After prayers",
    "Before sleep": "Before sleep",
    "Daily Istighfar": "Istighfar",
}

QUICK_DHIKR_PILLS: tuple[int, ...] = (33, 100, 300, 500)

# Darood presets matching DaroodStep.tsx
DAROOD_QUICK_PILLS: tuple[str, ...] = ("10", "20", "50", "100", "200", "500+")
DAROOD_PRESETS: tuple[int, ...] = (10, 20, 50, 100, 200, 500)

# Qur'an recitation presets matching RecitationStep.tsx
RECITATION_UNITS: tuple[str, ...] = ("Ayahs", "Pages", "Ruku", "Para (Juz)")
RECITATION_QUICK_PILLS: dict[str, tuple[int | float, ...]] = {
    "Ayahs": (5, 10, 20, 50),
    "Pages": (1, 2, 4, 10),
    "Ruku": (1, 2, 3, 5),
    "Para (Juz)": (0.25, 0.5, 1),
}

# Prayer target options matching PrayersStep.tsx
PRAYER_TARGET_OPTIONS: tuple[PrayerTargetOption, ...] = (
    PrayerTargetOption(
        target=5,
        label="All 5 prayers",
        sublabel="Fajr, Dhuhr, Asr, Maghrib, Isha",
        count_key="5",
    ),
    PrayerTargetOption(
        target=4,
        label="4 prayers",
        sublabel="Building daily consistency",
        count_key="4",
    ),
    PrayerTargetOption(
        target=3,
        label="3 prayers",
        sublabel="A solid daily foundation",
        count_key="3",
    ),
    PrayerTargetOption(
        target=2,
        label="1–2 prayers",
        sublabel="A gentle and steady start",
        count_key="1-2",
    ),
)

MISSED_PRAYERS_QUICK_PILLS: tuple[str, ...] = ("0", "5", "10", "25", "50+")

FIQH_OPTIONS: tuple[FiqhOption, ...] = (
    FiqhOption(
        key=Fiqh.HANAFI,
        label="Hanafi",
        arabic="حَنَفِي",
        timing_note="Later ‘Asr (double shadow)",
    ),
    FiqhOption(
        key=Fiqh.SHAFII,
        label="Shafi‘i",
        arabic="شَافِعِي",
        timing_note="Standard ‘Asr (single shadow)",
    ),
    FiqhOption(
        key=Fiqh.MALIKI,
        label="Maliki",
        arabic="مَالِكِي",
        timing_note="Standard ‘Asr (single shadow)",
    ),
    FiqhOption(
        key=Fiqh.HANBALI,
        label="Hanbali",
        arabic="حَنۢبَلِي",
        timing_note="Standard ‘Asr (single shadow)",
    ),
)

# Quranic reflections across Splash + all 8 Flow Steps
QURANIC_REFLECTIONS: dict[str, QuranicReflectionData] = {
    "splash": QuranicReflectionData(
        key="splash",
        arabic_text="أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ",
        reference="Surah Ar-Ra'd • 13:28",
        translation="“Verily, in the remembrance of Allah do hearts find rest.”",
    ),
    "prayers": QuranicReflectionData(
        key="prayers",
        arabic_text="وَأَقِمِ الصَّلَاةَ لِذِكْرِي",
        reference="Surah Ta-Ha · 20:14 · excerpt",
        translation="“Establish prayer for My remembrance.”",
    ),
    "darood": QuranicReflectionData(
        key="darood",
        arabic_text="إِنَّ اللَّهَ وَمَلَائِكَتَهُ يُصَلُّونَ عَلَى النَّبِيِّ",
        reference="Surah Al-Ahzab · 33:56 · excerpt",
        translation="“Indeed, Allah confers blessing upon the Prophet, and His angels [ask Him to do so].”",
    ),
    "remembrance": QuranicReflectionData(
        key="remembrance",
        arabic_text="فَاذْكُرُونِي أَذْكُرْكُمْ",
        reference="Surah Al-Baqarah · 2:152 · excerpt",
        translation="“So remember Me; I will remember you.”",
    ),
    "recitation": QuranicReflectionData(
        key="recitation",
        arabic_text="وَرَتِّلِ الْقُرْآنَ تَرْتِيلًا",
        reference="Surah Al-Muzzammil · 73:4 · excerpt",
        translation="“Recite the Qur’an with measured recitation.”",
    ),
    "missed_prayers": QuranicReflectionData(
        key="missed_prayers",
        arabic_text="لَا تَقْنَطُوا مِن رَّحْمَةِ اللَّهِ",
        reference="Surah Az-Zumar · 39:53 · excerpt",
        translation="“Do not despair of the mercy of Allah.”",
    ),
    "username": QuranicReflectionData(
        key="username",
        arabic_text="وَجَعَلْنَاكُمْ شُعُوبًا وَقَبَائِلَ لِتَعَارَفُوا",
        reference="Surah Al-Hujurat · 49:13 · excerpt",
        translation="“And We made you into peoples and tribes, that you may know one another.”",
    ),
    "prayer_settings": QuranicReflectionData(
        key="prayer_settings",
        arabic_text="فَأَقِمْ وَجْهَكَ لِلدِّينِ حَنِيفًا",
        reference="Surah Ar-Rum · 30:30 · excerpt",
        translation="“So direct your face toward the religion, upright in faith.”",
    ),
    "arrival": QuranicReflectionData(
        key="arrival",
        arabic_text="أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ",
        reference="Surah Ar-Ra‘d · 13:28 · excerpt",
        translation="“Surely, in the remembrance of Allah do hearts find rest.”",
    ),
}


# ---------------------------------------------------------------------------
# Username validation (matching src/steps/userNameForm.ts)
# ---------------------------------------------------------------------------

USERNAME_STEP = 6
NAME_MAX_LENGTH = 32

_NOT_A_LETTER_RE = re.compile(r"[0-9!-/:-@\[-\`{-~]")
_NAME_PUNCTUATION_RE = re.compile(r"['’.\-\s]")


def validate_username(value: str) -> tuple[bool, str | None]:
    """Validate a believer's display name matching userNameForm.ts.

    Returns (is_valid, error_message_or_none).
    Supports Latin, Arabic, Urdu, and any Unicode script with combining marks,
    while rejecting digits and ASCII punctuation other than ['’.- ] and whitespace.
    """
    name = value.strip()
    letters = _NAME_PUNCTUATION_RE.sub("", name)

    if len(name) == 0:
        return False, "Please tell us your name so we can greet you."

    if _NOT_A_LETTER_RE.search(letters):
        return False, "Use letters, spaces, hyphens and apostrophes only."

    if len(letters) < 2:
        return False, "That name needs at least two letters."

    if len(name) > NAME_MAX_LENGTH:
        return False, f"Keep it to {NAME_MAX_LENGTH} characters or fewer."

    return True, None
