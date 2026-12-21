"""Feature engineering shared by TRAINING and the API.

Using one module for both guarantees the same features in the same order.

Features used (all available at prediction time):
  type, amount, oldbalanceOrg, newbalanceOrig, oldbalanceDest, newbalanceDest,
  hour (= step % 24), errorBalanceOrig, errorBalanceDest, origEmptied

Excluded on purpose:
  nameOrig / nameDest  - identifiers; the model would memorise accounts, not behaviour.
  isFlaggedFraud       - produced by the simulator's own rule, so it leaks label logic.
  isFraud              - the target.
  step (raw)           - grows over time and would not generalise; only hour-of-day is kept.
"""
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

TX_TYPES = ["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]
RAW_FEATURES = ["step", "type", "amount", "oldbalanceOrg", "newbalanceOrig",
                "oldbalanceDest", "newbalanceDest"]
NUMERIC_FEATURES = ["amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest",
                    "newbalanceDest", "hour", "errorBalanceOrig", "errorBalanceDest", "origEmptied"]
MONEY_COLUMNS = ["amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest",
                 "newbalanceDest", "errorBalanceOrig", "errorBalanceDest"]


def _signed_log(values):
    return np.sign(values) * np.log1p(np.abs(values))


def add_features(df):
    """Raw transaction columns -> model input columns (type + NUMERIC_FEATURES)."""
    df = df.copy()
    for col in ["amount", "oldbalanceOrg", "newbalanceOrig", "oldbalanceDest", "newbalanceDest", "step"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["hour"] = df["step"] % 24
    # If balances are consistent these are ~0 for debits; large values reveal tampering.
    df["errorBalanceOrig"] = df["newbalanceOrig"] + df["amount"] - df["oldbalanceOrg"]
    df["errorBalanceDest"] = df["oldbalanceDest"] + df["amount"] - df["newbalanceDest"]
    df["origEmptied"] = ((df["oldbalanceOrg"] > 0) & (df["newbalanceOrig"] == 0)).astype(int)
    for col in MONEY_COLUMNS:
        df[col] = _signed_log(df[col])   # tames the huge range of money values
    return df[["type"] + NUMERIC_FEATURES]


def build_preprocessor():
    """Unfitted preprocessing: feature engineering -> one-hot type + scaled numbers."""
    encode = ColumnTransformer(
        [
            ("type", OneHotEncoder(categories=[TX_TYPES], handle_unknown="ignore"), ["type"]),
            ("num", StandardScaler(), NUMERIC_FEATURES),
        ]
    )
    return Pipeline([("features", FunctionTransformer(add_features, validate=False)), ("encode", encode)])


def records_to_frame(records):
    """List of validated dicts -> DataFrame with columns in the exact training order."""
    return pd.DataFrame(records)[RAW_FEATURES]
