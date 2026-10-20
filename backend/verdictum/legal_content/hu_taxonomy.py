"""Hungarian legal profile taxonomy: case types, procedural stages and drafting objectives.

A copy of ``verdictum.seed.TAXONOMY`` (the demo firms' categories) as :class:`TaxonomySeed` rows, so the
Hungarian profile can be installed like any other (``services.legal_profiles``, the CLI
``--install-defaults``). A test keeps the two lists identical. Order is display order. The keys are the ones
the Hungarian default templates (``services.template_library.DEFAULT_TEMPLATES``) refer to.
"""

from __future__ import annotations

from typing import Final

from verdictum.legal_content import TaxonomySeed


def _item(kind: str, key: str, hu: str, en: str) -> TaxonomySeed:
    return TaxonomySeed(kind=kind, key=key, labels={"hu": hu, "en": en})


HU_TAXONOMY: Final[tuple[TaxonomySeed, ...]] = (
    # ------------------------------------------------------------------ case types
    _item("case_type", "polgari", "Polgári jog", "Civil law"),
    _item("case_type", "munkajog", "Munkajog", "Employment law"),
    _item("case_type", "gazdasagi", "Gazdasági jog", "Commercial law"),
    _item("case_type", "csaladjog", "Családjog", "Family law"),
    _item("case_type", "kozigazgatasi", "Közigazgatási jog", "Administrative law"),
    # ------------------------------------------------------------------ procedural stages
    _item("procedural_stage", "peren_kivuli", "Peren kívüli szakasz", "Pre-litigation"),
    _item("procedural_stage", "elsofoku", "Elsőfokú eljárás", "First instance"),
    _item("procedural_stage", "masodfoku", "Másodfokú eljárás", "Second instance"),
    _item("procedural_stage", "vegrehajtas", "Végrehajtás", "Enforcement"),
    # ------------------------------------------------------------------ objectives (drafting)
    _item("objective", "fizetesi_felszolitas", "Fizetési felszólítás", "Payment demand"),
    _item("objective", "keresetlevel", "Keresetlevél", "Statement of claim"),
    _item("objective", "ellenkerelem", "Ellenkérelem", "Statement of defence"),
    _item("objective", "fellebbezes", "Fellebbezés", "Appeal"),
    _item("objective", "jogi_velemeny", "Jogi vélemény", "Legal opinion"),
)
"""The fourteen Hungarian taxonomy items (labels ``hu`` and ``en``)."""

__all__ = ["HU_TAXONOMY"]
