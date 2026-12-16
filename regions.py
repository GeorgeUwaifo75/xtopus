"""Countries Xtopus supports and their first-level administrative divisions.

One list, used by the server (to validate building forms) and sent to the
pages (to fill the dropdowns), so both always agree. To add a country, add an
entry to COUNTRIES; the forms pick it up automatically.
"""

DEFAULT_COUNTRY = "Nigeria"

COUNTRIES = {
    "Nigeria": {
        "division": "State",
        "regions": [
            "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa", "Benue",
            "Borno", "Cross River", "Delta", "Ebonyi", "Edo", "Ekiti", "Enugu",
            "Federal Capital Territory (Abuja)", "Gombe", "Imo", "Jigawa", "Kaduna", "Kano",
            "Katsina", "Kebbi", "Kogi", "Kwara", "Lagos", "Nasarawa", "Niger", "Ogun",
            "Ondo", "Osun", "Oyo", "Plateau", "Rivers", "Sokoto", "Taraba", "Yobe",
            "Zamfara",
        ],
    },
    "Ghana": {
        "division": "Region",
        "regions": [
            "Ahafo", "Ashanti", "Bono", "Bono East", "Central", "Eastern",
            "Greater Accra", "North East", "Northern", "Oti", "Savannah",
            "Upper East", "Upper West", "Volta", "Western", "Western North",
        ],
    },
    "Kenya": {
        "division": "County",
        "regions": [
            "Baringo", "Bomet", "Bungoma", "Busia", "Elgeyo-Marakwet", "Embu",
            "Garissa", "Homa Bay", "Isiolo", "Kajiado", "Kakamega", "Kericho",
            "Kiambu", "Kilifi", "Kirinyaga", "Kisii", "Kisumu", "Kitui", "Kwale",
            "Laikipia", "Lamu", "Machakos", "Makueni", "Mandera", "Marsabit", "Meru",
            "Migori", "Mombasa", "Murang'a", "Nairobi", "Nakuru", "Nandi", "Narok",
            "Nyamira", "Nyandarua", "Nyeri", "Samburu", "Siaya", "Taita-Taveta",
            "Tana River", "Tharaka-Nithi", "Trans-Nzoia", "Turkana", "Uasin Gishu",
            "Vihiga", "Wajir", "West Pokot",
        ],
    },
    "Uganda": {
        "division": "Region",
        "regions": ["Central", "Eastern", "Northern", "Western"],
    },
    "Rwanda": {
        "division": "Province",
        "regions": ["Kigali City", "Eastern", "Northern", "Southern", "Western"],
    },
    "South Africa": {
        "division": "Province",
        "regions": [
            "Eastern Cape", "Free State", "Gauteng", "KwaZulu-Natal", "Limpopo",
            "Mpumalanga", "North West", "Northern Cape", "Western Cape",
        ],
    },
}


def division_name(country: str) -> str:
    return COUNTRIES.get(country, {}).get("division", "State")


def validate_location(country, state):
    """Return (country, state) cleaned up, or raise ValueError with a message
    a user can act on. A missing country means Nigeria (older forms)."""
    country = (country or DEFAULT_COUNTRY).strip()
    if country not in COUNTRIES:
        raise ValueError(f"Choose one of: {', '.join(COUNTRIES)}")
    state = (state or "").strip()
    # tolerate "Lagos State" / "lagos" typed into older forms
    if state.lower().endswith(" state"):
        state = state[:-6].strip()
    if country == "Nigeria" and state.lower() in ("fct", "abuja", "federal capital territory"):
        state = "Federal Capital Territory (Abuja)"
    regions = COUNTRIES[country]["regions"]
    match = next((r for r in regions if r.lower() == state.lower()), None)
    if not match:
        raise ValueError(f"Choose a {division_name(country).lower()} in {country} from the list")
    return country, match
