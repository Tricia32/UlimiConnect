"""
USSD app — no local tables. Farmer PIN / lock / language live on ``farmers.Farmer``;
ephemeral state is stored in Redis (see ``session.py``).
"""
