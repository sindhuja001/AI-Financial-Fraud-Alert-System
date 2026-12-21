"""Synthetic PaySim-style data for DEMO MODE.

This is NOT the real PaySim dataset and NOT real-world data. It only mimics PaySim's
column layout and its broad fraud pattern (fraud occurs in TRANSFER / CASH_OUT and often
drains the sender's account) so the whole app can be run without downloading anything.
Any metric computed on it says nothing about real-world performance.
"""
import numpy as np
import pandas as pd

COLUMNS = ["step", "type", "amount", "nameOrig", "oldbalanceOrg", "newbalanceOrig",
           "nameDest", "oldbalanceDest", "newbalanceDest", "isFraud", "isFlaggedFraud"]


def generate_demo_transactions(n=60000, fraud_rate=0.015, seed=42):
    rng = np.random.default_rng(seed)
    n_fraud = max(10, int(n * fraud_rate))
    n_legit = n - n_fraud

    # ---------------- legitimate transactions ----------------
    types = rng.choice(["CASH_OUT", "PAYMENT", "CASH_IN", "TRANSFER", "DEBIT"], size=n_legit,
                       p=[0.35, 0.34, 0.22, 0.08, 0.01])
    amount = np.round(rng.lognormal(mean=9.0, sigma=1.3, size=n_legit), 2)
    old_org = np.round(rng.lognormal(mean=10.0, sigma=1.6, size=n_legit), 2)
    old_org[rng.random(n_legit) < 0.25] = 0.0
    debit = types != "CASH_IN"
    # make sure a debit is affordable (like most real legit transactions)
    need = debit & (old_org < amount)
    old_org[need] = np.round(amount[need] * rng.uniform(1.0, 6.0, need.sum()), 2)
    emptied = debit & (rng.random(n_legit) < 0.04)      # some honest users empty their account
    amount[emptied] = old_org[emptied]
    new_org = np.where(types == "CASH_IN", old_org + amount, old_org - amount)
    new_org = np.round(np.maximum(new_org, 0), 2)
    merchant = np.isin(types, ["PAYMENT", "DEBIT"])
    old_dest = np.round(rng.lognormal(9.5, 1.8, n_legit), 2)
    old_dest[merchant | (rng.random(n_legit) < 0.3)] = 0.0
    new_dest = np.where(merchant | (rng.random(n_legit) < 0.2), old_dest, old_dest + amount)
    legit = pd.DataFrame({
        "type": types, "amount": amount, "oldbalanceOrg": old_org, "newbalanceOrig": new_org,
        "oldbalanceDest": old_dest, "newbalanceDest": np.round(new_dest, 2), "isFraud": 0,
        "dest_merchant": merchant,
    })

    # ---------------- fraudulent transactions ----------------
    f_types = rng.choice(["TRANSFER", "CASH_OUT"], size=n_fraud)
    small = rng.random(n_fraud) < 0.15                    # 15% look like ordinary small payments
    f_old = np.round(np.where(small, rng.lognormal(9.5, 1.0, n_fraud), rng.lognormal(11.6, 1.2, n_fraud)), 2)
    drain = rng.random(n_fraud) < 0.75
    f_amt = np.round(np.where(drain, f_old, f_old * rng.uniform(0.3, 0.95, n_fraud)), 2)
    f_new = np.round(f_old - f_amt, 2)
    f_old_dest = np.where(rng.random(n_fraud) < 0.6, 0.0, np.round(rng.lognormal(9.5, 1.8, n_fraud), 2))
    f_new_dest = np.where(rng.random(n_fraud) < 0.5, f_old_dest, f_old_dest + f_amt)
    fraud = pd.DataFrame({
        "type": f_types, "amount": f_amt, "oldbalanceOrg": f_old, "newbalanceOrig": f_new,
        "oldbalanceDest": f_old_dest, "newbalanceDest": np.round(f_new_dest, 2), "isFraud": 1,
        "dest_merchant": False,
    })

    df = pd.concat([legit, fraud], ignore_index=True)
    df = df.sample(frac=1, random_state=seed).reset_index(drop=True)
    df["step"] = np.sort(rng.integers(1, 721, size=len(df)))     # 30 days of hourly steps
    customers = rng.integers(100_000_000, 100_000_000 + 20_000, size=len(df))
    df["nameOrig"] = ["C" + str(c) for c in customers]
    dest_ids = rng.integers(200_000_000, 200_000_000 + 20_000, size=len(df))
    df["nameDest"] = [("M" if m else "C") + str(d) for m, d in zip(df["dest_merchant"], dest_ids)]
    df["isFlaggedFraud"] = ((df["type"] == "TRANSFER") & (df["amount"] > 200_000)).astype(int)
    return df[COLUMNS]
