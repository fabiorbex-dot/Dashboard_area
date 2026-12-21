from dashboard_engine.report.pdf_builder import build_screening_pdf


def test_pdf_starts_with_magic_and_escapes_html() -> None:
    pdf = build_screening_pdf(
        {
            "job_id": "11111111-1111-4111-8111-111111111111",
            "tenant_id": "tenant-test",
            "generated_at": "2026-12-03T12:00:00+00:00",
            "live": False,
            "result": {
                "context_summary": {
                    "lon": 18.03,
                    "lat": 40.18,
                    "tmax_c": 28,
                    "rain_mm": 2,
                    "wind_kmh": 18,
                    "ndvi": 0.45,
                    "ndwi": -0.1,
                    "sources": {"meteo": "offline"},
                    "partial_errors": [],
                },
                "evidence": [
                    {
                        "id": "ev-0",
                        "module": "ndvi",
                        "level": "BASSA",
                        "lon": 18.03,
                        "lat": 40.18,
                        "summary": '<script>alert("x")</script> stress',
                        "active": True,
                    }
                ],
                "disclaimer": "Screening only",
            },
        }
    )
    assert pdf.startswith(b"%PDF")
    # Raw script tag must not appear unescaped in PDF stream as injectable HTML
    assert b"<script>" not in pdf
