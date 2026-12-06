"""Compatibility wrapper for XGBoost under scikit-learn 1.6 tag checks."""

from sklearn.utils._tags import default_tags
from xgboost import XGBRegressor


class TaggedXGBRegressor(XGBRegressor):
    """XGBRegressor with explicit sklearn tags for pipeline compatibility."""

    def __sklearn_tags__(self):
        return default_tags(self)