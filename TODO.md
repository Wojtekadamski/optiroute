# TODO - Plany i kolejne etapy prac

**Aktualny plan produkcyjny (etap 1):** [roadmapa](docs/production-roadmap.md).
Poniższa lista jest historycznym planem pierwotnego prototypu.

Ten plik zawiera propozycje kolejnych etapów prac nad projektem OptiRoute. Będzie on używany do planowania, priorytetyzacji i śledzenia postępu.

Format:
- [status] Tytuł (priorytet) — krótki opis

Statusy: [TODO], [IN-PROGRESS], [DONE]

---

## Priorytet Wysoki

- [DONE] Zaktualizować README i dodać plik TODO (wysokie) — Dodać dokumentację postępu prac i planów rozwoju.
- [DONE] Integracja z TomTom API (wysokie) — Implementacja optymalizacji tras i pobierania geometrii.
- [DONE] Wizualizacja tras (wysokie) — Interaktywna mapa z react-leaflet.
- [TODO] Testy jednostkowe (wysokie):
  - Upload Service: walidacja CSV, obsługa błędów
  - Optimization Service: geokodowanie, optymalizacja
  - Results Service: obsługa statusów, format odpowiedzi
  - Frontend: komponenty React, integracja API
- [TODO] Dokumentacja API (OpenAPI / Swagger) (wysokie):
  - Automatyczna generacja dokumentacji FastAPI
  - Przykłady użycia dla każdego endpointu
  - Opis schematów danych
- [TODO] Mechanizmy retry/timeout i obsługa błędów (wysokie):
  - Nominatim: rate limiting, cache
  - TomTom: obsługa błędów API, retry
  - RabbitMQ: dead letter queue
  - Frontend: obsługa timeout, wskaźniki postępu

## Priorytet Średni

- [TODO] Monitoring i metryki (średni):
  - Prometheus: metryki aplikacji (latencja, błędy)
  - Grafana: dashboardy dla każdego serwisu
  - RabbitMQ: monitorowanie kolejek i konsumentów
  - Postgres: statystyki zapytań i wydajność
- [TODO] Healthchecks i readiness/liveness (średni):
  - Endpointy health dla każdego serwisu
  - Integracja z Docker Compose healthcheck
  - Monitoring dostępności API zewnętrznych
- [TODO] Walidacja i skalowanie (średni):
  - Walidacja struktury i zawartości CSV
  - Chunking dla dużych plików
  - Wsparcie dla wielu formatów wejściowych
  - Rate limiting na poziomie Nginx

## Priorytet Niski

- [TODO] CI/CD Pipeline (niski):
  - GitHub Actions dla testów i lintingu
  - Automatyczne buildy Docker na PR
  - Deploy na środowisko staging
  - Kontrola jakości kodu (SonarQube)

- [TODO] Mocki do testów (niski):
  - Mock serwer dla TomTom API
  - Mock serwer dla Nominatim
  - Mock serwer dla OpenWeatherMap/OpenAQ
  - Fixture'y dla testów integracyjnych

- [TODO] Optymalizacje (niski):
  - Cache geokodowania (Redis)
  - Batch processing dla dużych plików
  - Optymalizacja zapytań PostgreSQL
  - Kompresja odpowiedzi API

## Pomysły długoterminowe

- Alternatywni dostawcy routingu:
  - Integracja z OSRM (Open Source Routing Machine)
  - GraphHopper jako backup dla TomTom
  - Własny solver dla prostych tras

- Rozszerzenia UI:
  - Edycja trasy przez przeciąganie punktów
  - Priorytety dla przystanków
  - Ręczne dostrajanie algorytmu
  - Eksport do różnych formatów (PDF, GPX)

- Optymalizacje biznesowe:
  - Koszty paliwa i amortyzacji
  - Ograniczenia czasowe kierowców
  - Dynamiczne modyfikatory tras
  - Integracja z systemami GPS

---

Aby zaktualizować status zadania, edytuj odpowiednią linię zmieniając status na [IN-PROGRESS] lub [DONE] i dodaj krótką notkę z datą/komentarzem.
