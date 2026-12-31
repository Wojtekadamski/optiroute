# OptiRoute — kierunek produktu i plan produkcyjny

## Produkt

OptiRoute jest platformą dyspozytorską SaaS dla firm kurierskich, serwisowych
i dostawców usług terenowych. Firma jest granicą danych. Właściciel zarządza
zespołem, koordynator zleceniami, serwisant/kurier własnymi wizytami, klient
własnymi zgłoszeniami. Role są sprawdzane na serwerze, nie przez sam interfejs.

Przepływ:
Zgłoszenie → akceptacja/dyspozycja → przypisanie → plan trasy → realizacja →
potwierdzenie → historia i raport. Koordynator może ręcznie tworzyć punkt lub
zlecenie na rzecz klienta, zmieniać kolejność i ponownie przeliczać trasę.

## Etap 1 (ta zmiana)

- [x] Organizacja → konto właściciela i role koordynator/pracownik/klient.
- [x] Izolacja firmy na każdym publicznym odczycie i zapisie zleceń, kont,
  eksportów i wyników routingu; przypisanie pracownika po stabilnym ID.
- [x] Zgłoszenie klienta, punkt koordynatora, okno czasowe, priorytet,
  czas obsługi, statusy i historia. Anulowanie zamiast usuwania danych.
- [x] Responsywny startowy panel ról i spójny routing same-origin.
- [x] Nowe hasła Argon2id, wymagany sekret JWT, 15-minutowe tokeny,
  weryfikacja issuer/audience/version oraz bazy; brak publicznych portów
  bazy/brokera/cache. Żaden sekret domyślny nie jest zapisywany w repo.
- [x] Addytywna migracja PostgreSQL (historyczne nieprzypisane rekordy
  są kwarantannowane, nie są udostępniane innej firmie).
- [x] Bounded CSV, trwała nazwa generowana serwerem, autoryzowane wyniki,
  worker pomija nieprzypisane i powtórne zadania.
- [x] Testy tenant A/B, role, negatywne wejścia, historia, upload/worker.
- [ ] Fizyczny staging z HTTPS, migracja konkretnych historycznych kont,
  rotacja kluczy w panelach dostawców. Bez danych produkcyjnych.

## Etap 2 — zarządzanie zespołem i zleceniami (część operacyjna)

- [x] Dyspozytornia: liczniki, bieżące obciążenie pracowników i bez terminu.
- [x] Filtrowanie po dniu (lokalnej strefie użytkownika), statusie, pracowniku,
  wyszukiwaniu tytułów/adresów; kolejność planowanych wizyt.
- [x] Atomowy masowy przydział i cofnięcie przydziału, kontrola stanu i firmy.
- [x] Edycja okna wizyty, priorytetu i czasu obsługi przed rozpoczęciem;
  historia zmian z audytem zarządzających i publicznym zdarzeniem dla klienta.
- [x] Ograniczony eksport trasy dla dnia lub wizyt bez terminu.
- [ ] Rzeczywista optymalizacja przejazdów z ograniczeniami i przypisanie
  wielu pojazdów (odrębny etap 3). Obciążenie oznacza czas obsługi, nie ETA.

### Pozostałe prace etapu 2

Zaproszenia do organizacji, membership z wieloma firmami dla jednego konta,
odzyskiwanie hasła, bezpieczne sesje HttpOnly, revocation i CSRF.
Weryfikacja e-mail, limit prób per konto/IP, audit log, sprawdzanie uprawnień
dla wszystkich obiektów i operacji. Zarządzanie dostępnością pracowników;
statusy przyjęte, zaplanowane, w drodze i nieudane z powodem; przypisanie,
rezygnacja i zmiana terminu z trwałą historią. Własne formularze dla firm,
typ usługi, wymagane umiejętności, czas obsługi, strefy.

## Etap 3 — planowanie tras wielu pracowników

Wielopojazdowy VRP z oknami czasowymi, godzinami pracy, pojemnością oraz
priorytetem. Trwałe RoutePlan/RouteStop z identyfikatorem zlecenia, planowanym
czasem przyjazdu i czasem obsługi; algorytm nie może „zapomnieć” o punkcie.
Wyświetl nieprzypisane wizyty i przyczyny. Zatwierdzanie tras przez
koordynatora, przeliczenie w razie zdarzeń. Nie deklaruj optymalności bez
udokumentowanego solvera. Rozdziel trasę planowaną od faktycznej; opcjonalny
GPS tylko za zgodą i w ograniczonym czasie, nie ciągłe śledzenie domyślnie.
Integracja z providerem geokodowania i routingu zgodnym z licencją oraz
limitami, rozdzielone koszty, cache, kontrola danych i błąd częściowy.

## Etap 4 — dopracowane interfejsy

Panel właściciela/koordynatora na PC: lista, mapa, kalendarz, obciążenie
pracowników i nieprzypisane zgłoszenia. Mobilny panel pracownika: następna
wizyta, nawigacja, przyciski statusu, offline queue, zdjęcie/podpis tylko
zgodnie z zasadami prywatności. Portal klienta: zgłoszenie, termin, status
i powiadomienia. PWA przed osobnym APK; testy szerokości ekranu.

## Etap 5 — produkcja

TLS, zarządzanie sekretami, rotacja dotychczas ujawnionych kluczy, migracje
z wersjonowaniem i rollbackiem, deduplikacja/retry/DLQ i outbox, limity
per firma, monitoring metryk i logi bez danych osobowych, kopie z próbą
odtworzenia, testy E2E i izolacji. Polityka retencji i usuwania danych
oraz weryfikacja podstaw prawnych dla danych klientów, adresów i ewentualnego
GPS, dostawcy usług i warunki licencyjne. Dopiero potem pilotaż na jednej
firmie i stopniowe zwiększenie ruchu.

## Metodyka integracji pogody

Stare mnożniki procentowe nie były włączone do workera i nie stanowiły
zweryfikowanych danych. OpenAQ v2 jest wycofany; nie odpytujemy starych
endpointów. Przyszłe, aktualne źródło prognoz (np. warstwa Atmosphere po
sprawdzeniu warunków komercyjnych) powinno oceniać trasę i czas wizyt,
bez zmyślonych wartości. Dodać flagi niepewności, kalibrację na realnych
anonimizowanych czasach i możliwość wyłączenia korekty.

## Znane ograniczenia etapu 1

Jedno konto należy do jednej firmy; owner tworzy konto klienta/pracownika
z hasłem początkowym, publiczna rejestracja zakłada nową firmę. Brak zaproszeń,
weryfikacji poczty, resetu hasła, refresh i natywnego GPS. Token istnieje
w sessionStorage, nie w trwałym LocalStorage; docelowo HttpOnly. Nie ma
automatycznego przydzielania zleceń ani trasy uwzględniającej okna/czas obsługi;
CSV routing wciąż pierwsza wersja kolejności punktów. Dane produkcyjne,
powiadomienia, płatne integracje i zewnętrzny deployment są poza etapem.
