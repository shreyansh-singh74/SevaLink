"""Rebuild the public shelter snapshot from DUSIB reports and reviewed landmark hints (Python 3.10+)."""
import argparse
import html
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

LIST = "https://delhishelterboard.in/occupancy-report/index-ag2.php"
MAP = "https://delhishelterboard.in/night-shelter/map/"
LANDMARKS = "https://delhishelterboard.in/main/?page_id=2100"
# NS code -> (expected text in current name, older list serial, edited location hint).
# These are manually matched places, never a numeric join on serial or agency.
# Keep property, block, floor and site numbers when they distinguish nearby shelters.
LOCATION_HINTS = {
    "001": ("Delhi Gate", 1, "Main Bazar, Delhi Gate, near Jain Mandir"),
    "002": ("Katra Maula", 2, "7821 Katra Maula Baksh, near Roshanara Bagh roundabout, Roshanara Road"),
    "003": ("Kabool Nagar", 3, "GT Road, Shahdara, near Sai Baba Mandir"),
    "004": ("Sarai Pipal Thala", 4, "Near Peer Baba Ki Majaar, beside Fruit Mandi"),
    "005": ("Shahzada Bagh", 5, "Industrial Area, near BSES substation, opposite Balaji Charitable Hospital"),
    "006": ("Mukharjee Market", 6, "Rani Jhansi Road, near Mama Bhanja Mazar"),
    "007": ("Lahori Gate", 7, "Walled City Museum building, Lahori Gate Chowk, near police station"),
    "008": ("Raja Garden-08", 8, "Opposite DTC Terminal, Raja Garden"),
    "011": ("Fatehpuri Old Delhi", 11, "Opposite Sports Club, Old Delhi Railway Station"),
    "013": ("10615", 13, "Ram Kumar Marg, near Motia Khan Chowk"),
    "014": ("10788-89", 14, "Ram Kumar Marg, near Motia Khan Chowk"),
    "015": ("6108", 15, "Ram Kumar Marg, near Shanker Piayoo"),
    "016": ("Gali Tel Mill", 16, "Behind Peela Katra, near 32 tenements"),
    "018": ("Regharpura", 18, "Near 100 Quarter, Regarpura, Karol Bagh"),
    "019": ("Nand Nagari", 19, "Gagan Cinema, opposite Subzi Mandi"),
    "020": ("Kabir Basti Malka Ganj", 20, "MCD Primary School, Malka Ganj, beside NDPL substation"),
    "021": ("Sarai Phoosh", 21, "Near Furniture Market"),
    "022": ("Phool Mandi", 22, "Opposite Railway Staff Colony, Mori Gate"),
    "023": ("Chabi Ganj", 23, "Ram Bazaar, Kashmere Gate"),
    "024": ("Kotla Mubarakpur Ground Floor", 24, "Near Bapu Park"),
    "025": ("1546-51", 25, "Gali Arya Samaj, Ajmere Gate"),
    "026": ("Hanuman Mandir Yamuna Bazar", 26, "MCD building, near Praachin Hanuman Mandir"),
    "027": ("Ganda Nallah", 27, "Panja Shariff, Kashmere Gate"),
    "028": ("Commercial Building Motia Khan", 28, "Near BSES electricity office, Motia Khan"),
    "029": ("6562", 29, "Behind Fire Brigade office, Idgah Chowk"),
    "032": ("9386-87", 32, "Gali No. 9, Multani Dhanda"),
    "034": ("L Block Pratap Nagar", 34, "Near Andha Mughal"),
    "035": ("Kharian Mohalla", 35, "Property 8084-85/XII, near Plazaa building, Roshanara Road"),
    "037": ("Tank Road Bapa Nagar", 37, "Community Centre, Tank Road Main Bazar"),
    "038": ("A Block Motia Khan", 38, "Sardar Thana Road, near Richmond Hotel"),
    "039": ("Padam Nagar", 39, "Near Sarai Rohila police station"),
    "041": ("Sector 3 PH I Dwarka", 41, "Near BSES transformer"),
    "042": ("Sector 3 PH II Dwarka", 42, "Near BSES transformer"),
    "043": ("Sector 1 Dwarka", 43, "Near electoral roll office"),
    "045": ("Block E Bawana", 45, "Near Shani Hanuman Mandir, Canal Bawana"),
    "046": ("Rohini Sector 26", 46, "846 Plots, JJ Cluster"),
    "048": ("HMP Khayala", 48, "Near MCD cement godown"),
    "049": ("2541-51", 49, "Gali Lajpat Rai, near Delhi Police Bhawan, Asaf Ali Road"),
    "051": ("2819", 51, "Gali Shankar, Bazar Sitaram"),
    "053": ("797", 53, "Kundewalan Gali, Ajmere Gate"),
    "054": ("3329-30", 54, "Kucha Taraganj, Main Bazar, Delhi Gate"),
    "056": ("1675", 56, "Behind Hamdard building, Himmat Garh"),
    "058": ("811/1", 58, "Chhota Bazar, Kashmere Gate"),
    "059": ("Aruna colony", 59, "Gali No. 1, opposite Gurudwara Majnu Ka Tilla"),
    "062": ("Sunlight Colony", 62, "Behind Gurdwara, Ring Road"),
    "063": ("Community Hall Kalkaji", 63, "Near DDA Flats, Dhobi Ghat"),
    "064": ("F Block New Seemapuri", 64, "Resettlement Colony"),
    "065": ("Kotla Mubrakpur First Floor", 65, "Community Hall"),
    "066": ("Hall No 4 Fatehpuri", 66, "Old Delhi Railway Station"),
    "068": ("Azad Pur BVK", 67, "Mandirwala Park, Lal Bagh"),
    "069": ("Trilokpuri BVK", 68, "Block 31, near gas godown"),
    "074": ("BVK Goyala", 73, "Goyala Dairy, Najafgarh"),
    "077": ("Gokalpuri", 76, "BVK, near State Bank"),
    "084": ("Bangla Sahib for Male", 86, "Near Gurudwara Bangla Sahib"),
    "093": ("Hari Nagar Beri Wala", 95, "Near cremation ground"),
    "096": ("Mansarover Park 1", 98, "Lal Bagh, Shahdara"),
    "098": ("Yamuna Bazar Old Bridge", 100, "Near rickshaw stand"),
    "099": ("Jama Masjid 1", 102, "Urdu Park"),
    "101": ("Jama Masjid ii Male", 103, "Opposite Meena Bazar"),
    "104": ("Gurudwara Bangla Sahib", 106, "Near Traffic Park"),
    "111": ("Chilla Goan dist Centre", 113, "Near fire station, Mayur Vihar Extension"),
    "112": ("Nasirpur", 115, "Near Dashrathpuri bus stop"),
    "113": ("Jama Masjid iii Family", 116, "Opposite Meena Bazar"),
    "114": ("Jama Masjid IV", 117, "Urdu Park"),
    "117": ("Raza Bazar Bangla Sahib", 120, "Near Traffic Police office"),
    "122": ("Taimur Nagar", 125, "Near Okhla Village"),
    "125": ("Mansrover Park 2", 128, "Lal Bagh, Shahdara"),
    "141": ("Ram Lila Ground Nand Nagri", 145, "Near petrol pump"),
    "143": ("Sector 12 Dwarka", 148, "Near Metro station"),
    "146": ("Panchsheel Garden", 144, "Near EDMC office"),
}
OUTPUT = Path(__file__).resolve().parents[1] / "frontend/public/data/delhi-shelters.json"
TYPES = {"RCC BUILDING", "PORTA CABIN", "TEMPORARY BUILDING", "TENT",
         "Summer Shelters", "SPECIAL DRIVE"}


def load(url, path):
    if path:
        return path.read_text(encoding="utf-8")
    with urlopen(url, timeout=90) as response:
        return response.read().decode("utf-8")


def clean(text):
    return " ".join(html.unescape(re.sub("<[^>]+>", " ", text)).split())


def coordinate(raw):
    if not raw:
        return None, None, "notListed"
    first, second = map(float, raw.split(","))
    if first == second == 0:
        return None, None, "zeroPair"
    # DUSIB mixes longitude-first and latitude-first links. Accept only a
    # unique Delhi-area interpretation. This is a range check, not geocoding.
    for lat, lon, status in [(first, second, "asListed"), (second, first, "reversed")]:
        if 28.4 <= lat <= 28.9 and 76.83 <= lon <= 77.36:
            return lat, lon, status
    return None, None, "outsideBounds"


def name_key(label):
    # The map normalizes punctuation and whitespace in its location labels.
    return re.sub(r"[^a-z0-9]", "", label.casefold())


def add_landmarks(snapshot):
    snapshot["landmarkSourceUrl"] = LANDMARKS
    snapshot["notes"] = (
        "Includes seasonal sites. Address combines an older DUSIB landmark hint, where "
        "matched, with the district label. Neither landmarks nor pins verify entrances. "
        "Capacity does not indicate availability, occupancy or blanket needs. "
        "Confirm the site and operating status before dispatch."
    )
    matched = 0
    for row in snapshot["shelters"]:
        hint = LOCATION_HINTS.get(row["id"])
        if not hint or name_key(hint[0]) not in name_key(row["name"]):
            continue
        _, serial, landmark = hint
        row["landmark"] = landmark
        row["landmarkSourceRow"] = serial
        row["address"] = ", ".join(filter(None, (landmark, row["district"], "Delhi")))
        matched += 1
    snapshot["stats"]["landmarks"] = matched
    return snapshot


def build(report, locations):
    points = {}
    links = r'google\.com/maps/place/([^"]+)">([0-9]+)</a>\s*<span[^>]*>(.*?)</span>'
    for pair, code, label in re.findall(links, locations, re.S):
        if int(code) in points:
            raise ValueError(f"Duplicate map code {code}")
        points[int(code)] = pair, clean(label)
    last_update = re.search(r"Report Last Updated on\s*([^<]+)", report)
    shelters = []
    serial = excluded = 0
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", report, re.I | re.S):
        cells = [clean(v) for v in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)]
        if len(cells) != 12 or not cells[0].isdecimal():
            continue
        serial += 1
        if int(cells[0]) != serial:
            raise ValueError("Missing directory row. Inspect the source before publishing.")
        _, code, district, name, category, capacity, revised = cells[:7]
        if category == "GNCTD Food Center":
            excluded += 1
            continue
        if category not in TYPES or not name:
            raise ValueError(f"Unexpected DUSIB record {code}, type {category}")
        pair, map_name = points.get(int(code), (None, None))
        lat, lon, status = coordinate(pair)
        if lat is not None and name_key(name) != name_key(map_name):
            raise ValueError(f"Directory and map names disagree for shelter {code}")
        shelters.append({
            "id": code.zfill(3), "name": name, "district": district or None,
            "address": f"{district}, Delhi" if district else "Delhi",
            "category": category, "capacity": int(capacity), "revisedCapacity": int(revised),
            "latitude": lat, "longitude": lon, "coordinateStatus": status,
        })
    mapped = {(s["latitude"], s["longitude"]) for s in shelters if s["latitude"] is not None}
    if not last_update or "</html>" not in report or "</html>" not in locations or not mapped:
        raise ValueError("Incomplete sources. Retaining the previous snapshot.")
    if len({s["id"] for s in shelters}) != len(shelters):
        raise ValueError("Duplicate directory codes")
    return add_landmarks({
        "source": "Delhi Urban Shelter Improvement Board (DUSIB)",
        "sourceUrl": LIST, "mapUrl": MAP,
        "retrievedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "reportUpdated": clean(last_update[1]),
        "stats": {"records": len(shelters), "excludedFoodCenters": excluded,
                  "uniqueLocations": len(mapped),
                  "coordinateStatus": dict(Counter(s["coordinateStatus"] for s in shelters))},
        "shelters": shelters,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Previously downloaded DUSIB directory HTML")
    parser.add_argument("--map", type=Path, help="Previously downloaded DUSIB map HTML")
    args = parser.parse_args()
    payload = build(load(LIST, args.report), load(MAP, args.map))
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    OUTPUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(payload["stats"])
