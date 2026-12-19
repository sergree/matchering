# Copyright (C) 2016-2027 Sergree
# GPLv3, see LICENSE for more details.

"""Level analysis and mid/side EQ for the mastering stages."""

from .match_frequencies import convolve, get_fir
from .match_levels import (
    ReferenceAnalysis,
    analyze_levels,
    analyze_reference,
    get_average_rms,
    get_lpis_and_match_rms,
    get_rms_c_and_amplify_pair,
    measure_reference,
    normalize_reference,
    reference_pieces,
)
