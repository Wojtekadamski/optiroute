# OptiRoute

Platforma dla firm świadczących usługi terenowe: kurierów, serwisantów i
dostawców. Docelowo obsługuje zgłoszenia klientów, dyspozycję, harmonogram
i optymalizację tras oraz potwierdzanie realizacji.

## Etap 1 — lokalna wersja testowa

**Nie jest jeszcze gotowa do publicznego wdrożenia z prawdziwymi danymi.**
Ten etap zastępuje otwarte API prototypu izolacją firm i rolami oraz pozwala
przetestować pełny obieg zgłoszenia w odizolowanym środowisku:

1. Zarejestruj nową firmę (konto właściciela).
2. Właściciel tworzy w swoim panelu konta koordynatora, kuriera/serwisanta
   i klienta. Klient na razie nie dołącza sam do istniejącej firmy.
3. Klient tworzy własne zgłoszenie; koordynator może dodać punkt albo zlecenie
   dla klienta swojej firmy, ustawić priorytet, czas obsługi i okno wizyty.
4. Właściciel/koordynator przypisuje pracownika. Pracownik rozpoczyna
   i kończy realizację. Klient śledzi stan, a uczestnicy widzą historię.
5. Pracownik może wyeksportować adresy własnych aktywnych zleceń i zlecić
   obliczenie kolejności. Router wymaga skonfigurowanego, zgodnego z warunkami
   licencji geokodera i nowego klucza TomTom. Bez nich zadanie kończy się
   uczciwym komunikatem, nie fikcyjną trasą.

Pracujemy na pojedynczym koncie w jednej firmie. W kolejnej wersji zaproszenia
i członkostwa wielu firm, weryfikacja e-mail, sesje odnawialne, kosztorys,
harmonogram tras, przesunięcia wizyt, ograniczenia pracy i powiadomienia.

## Uruchomienie lokalne (Docker Compose v2)

Dla **nowej pustej instalacji**:

```powershell
python scripts/init-dev-env.py
docker compose up --build -d
```

Otwórz http://localhost:8080. Skrypt tworzy losowe lokalne hasła i sekret JWT,
nigdy ich nie wypisuje ani nie nadpisuje istniejącego `.env`. Nie udostępniaj
tego pliku. Baza, broker, Redis i backend nie mają publicznych portów;
Nginx nasłuchuje tylko na localhost. Frontend jest budowany statycznie, nie
uruchamia serwera deweloperskiego Vite.

Przy **istniejącej bazie z prototypu**: najpierw wykonaj i zweryfikuj kopię
PostgreSQL i wolumenów. Zachowaj bieżące dane logowania Postgresa/RabbitMQ lub
zmień je kontrolowaną procedurą po stronie usług (zmiana zmiennej środowiskowej
na istniejącym wolumenie nie resetuje hasła). Migracja dodaje kolumny i tabele
bez kasowania starych danych. Historyczne konta, zlecenia i zadania bez
identyfikatora firmy pozostają niedostępne. Nie przypisujemy ich automatycznie
do jednej firmy; osobny proces migracji/zgody właściciela jest potrzebny.
Nie uruchamiaj wersji na istniejącym produkcyjnym wolumenie bez planu migracji.

```powershell
docker compose logs -f
docker compose down
```

Nie używaj `down -v` przy danych, które chcesz zachować.

## Architektura

- React/TypeScript/Vite (mapa Leaflet) i startowy responsywny panel ról.
- FastAPI: API kont i zleceń, upload, wyniki; wspólny model SQLAlchemy
  w `shared/optiroute_core/`, PostgreSQL i migracja addytywna.
- RabbitMQ: zadania routingu, worker odrębny od API, Redis do cache sprawdzonego
  geokodowania. Dostawca routingu TomTom (optymalizacja i geometria).
- Nginx: routing same-origin, podstawowe limity zapytań i rozmiarów.
- Usługa środowiskowa pozostaje wewnętrzna i zwraca niedostępne dane.
  Poprzedni OpenAQ v2 został wycofany; nie wywołujemy go.

## Bezpieczeństwo i ograniczenia

Argon2id, token z 15-minutowym terminem, issuer/audience, unieważnienie po
zmianie hasła; API ponownie weryfikuje tożsamość i firmę w bazie.
Kontrole obiektowe zleceń, użytkowników i zadań routingu; UUID nie jest
mechanizmem autoryzacji. Tokeny nie są zapisywane trwale w localStorage;
docelowo sesje HttpOnly, CSRF, odzyskiwanie i weryfikacja e-mail oraz audyt.
Ścieżki wejściowe CSV generowane przez serwer, limity rozmiaru/wierszy, CSV
eksportowany per żądanie z ochroną przed formułami arkusza.
Nie ma automatycznego wykorzystywania publicznego Nominatim do autocomplete
ani kosztów z nieautoryzowanego dostępu. Zgodność i budżet dostawców należy
zweryfikować przed konfiguracją. Luki w historycznych commitach nie znikają
po zmianie kodu: **unieważnij wcześniej ujawnione sekrety/klucze usług**.

Zobacz [plan produkcyjny i kryteria akceptacji](docs/production-roadmap.md).

Projekt rozwija pierwotny prototyp zespołowy; wcześniejsze wdrożenia
i wkład autorów pozostają w historii Git. Ten etap zmienia architekturę
autoryzacji i panel, bez usuwania danych historycznych.
