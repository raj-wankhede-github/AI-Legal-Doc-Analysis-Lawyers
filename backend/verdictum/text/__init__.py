"""Script-aware text utilities shared by ingestion, search, verification and the AI context.

* :mod:`verdictum.text.scripts`: the word pattern, query normalisation, search and match folding, grapheme
  clusters, script statistics, the token estimate and the OCR danda restoration;
* :mod:`verdictum.text.lexicon`: Hindi and Marathi word lists (stopwords, negations, detection markers,
  abbreviations) and the light Devanagari stemmer.

Stored text is never folded: ``DocumentPage.text`` stays exactly as extracted (for Hindi OCR pages, extraction
includes turning a ``|`` read for a danda back into the danda). Only search keys and verification keys go
through the folding functions.
"""
