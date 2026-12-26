:description: Explore papers that use Matchering to compare mastering methods,
    simulate dubbing and master music generated with ACE-Step.

Research using Matchering
=========================

Researchers have used Matchering to compare mastering methods and to
match dialogue to an existing soundtrack. These papers describe how
they used the software.

Mastering
---------

- **Koo et al., ISMIR 2025.** The authors evaluated Matchering alongside
  other methods for matching the sound of a reference track. See
  section 4.4 and Table 1 of
  `ITO-Master <https://arxiv.org/html/2506.16889v3>`_.
- **Sokoltsova and Shagrova, 2026.** The authors compared two models
  with Matchering 2.0 and iZotope Ozone 11 using audio measurements and
  ratings from 12 sound engineers. See pages 4 to 7 of the
  `study on equalization and compression <https://moitvivt.ru/ru/journal/pdf?id=2429#page=4>`_
  (PDF, in Russian).

Other applications
------------------

- **Singh et al., CVPR 2024.** To simulate dubbing, the authors used
  pyloudnorm and Matchering to match the loudness and EQ of a new
  soundtrack to the original. See step 6 on page 8 of
  `Looking Similar, Sounding Different <https://openaccess.thecvf.com/content/CVPR2024/papers/Singh_Looking_Similar_Sounding_Different_Leveraging_Counterfactual_Cross-Modal_Pairs_for_Audiovisual_CVPR_2024_paper.pdf#page=8>`_
  (PDF).
- **Chawla, 2026.** The
  `JokerOS preprint <https://zenodo.org/records/19549964>`_
  describes an optional mastering step after music generation with ACE-Step.

Using Matchering in a paper? Please cite the version you used. See
`CITATION.cff <https://github.com/sergree/matchering/blob/master/CITATION.cff>`_.
