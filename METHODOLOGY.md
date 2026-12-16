# Analytical methodology

The retained code computes adjacent brand-age cohort price retention, within-segment price variability and an inventory score weighted by retention, price, log listing volume and stability. Percentile clipping and observation thresholds are visible in the Python source.

Price-model evaluation uses training-fold preprocessing, a fold-specific median baseline and GroupKFold by vehicle model. Linear Regression and Gradient Boosting are evaluated on raw and log-price targets. Age-based simple exponential smoothing is a cross-sectional age trajectory, not a calendar forecast.

Regional supply scoring uses registration volume and a maker-mix listing-price proxy. An undated registration snapshot does not establish growth or demand. Listing prices are not realised transaction prices, profit or causal effects.

Power BI displays locally calculated scores and model outputs. Its DAX measures define counts, medians, ratios, rankings and comparisons. No DAX result values or empirical findings are included in this publication.

Original analytical methods are retained; this is a packaging change, not a new model-development or validation run.
