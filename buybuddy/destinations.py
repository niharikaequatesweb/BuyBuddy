"""Illustrative Indian service areas and demo ETA rules (not live carrier data)."""
from datetime import date, timedelta

CITIES={
    "Tier 1":("Ahmedabad","Bengaluru","Chennai","Delhi","Hyderabad","Kolkata","Mumbai","Pune"),
    "Tier 2":("Agra","Amritsar","Bhopal","Bhubaneswar","Chandigarh","Coimbatore","Dehradun","Gurugram","Indore","Jaipur","Jodhpur","Kanpur","Kochi","Lucknow","Ludhiana","Mysuru","Nagpur","Nashik","Noida","Patna","Raipur","Rajkot","Ranchi","Surat","Thiruvananthapuram","Udaipur","Vadodara","Varanasi","Visakhapatnam"),
}
CITY_TIERS={city:tier for tier,cities in CITIES.items() for city in cities}

def destination(db,checkout_id):
    row=db.execute("SELECT city,tier FROM checkout_destinations WHERE checkout_id=?",(checkout_id,)).fetchone()
    return dict(row) if row else {}

def estimated_date(tier=None):
    return (date.today()+timedelta(days=3 if tier=="Tier 1" else 5)).isoformat()

def eta_for_checkout(db,checkout_id):
    return estimated_date(destination(db,checkout_id).get("tier"))
