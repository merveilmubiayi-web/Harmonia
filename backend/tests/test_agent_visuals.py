from app.orchestrator.graph import _trusted_visual_candidates


def test_only_https_images_returned_by_search_are_passed_to_atlas():
    instruction = """
IMAGES CANDIDATES (URL directes retournées par le fournisseur ; utiliser uniquement si pertinentes) :
[
  {"url": "https://images.example.test/photo.jpg", "caption": "Photo vérifiée", "source_url": "https://images.example.test/photo.jpg"},
  {"url": "http://unsafe.example.test/photo.jpg", "caption": "Non sécurisée"},
  {"url": "javascript:alert(1)", "caption": "Invalide"}
]
Cite les URL exactes dans sources.
"""
    visuals = _trusted_visual_candidates(instruction)
    assert visuals == [{
        "url": "https://images.example.test/photo.jpg",
        "caption": "Photo vérifiée",
        "source_url": "https://images.example.test/photo.jpg",
    }]


def test_visuals_are_empty_when_search_returned_no_image_candidates():
    assert _trusted_visual_candidates("Aucun résultat image disponible.") == []
