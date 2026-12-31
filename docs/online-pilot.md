# OptiRoute — uruchomienie online (pilot)

Docelowo jedna domena HTTPS dla telefonu, tabletu i komputera. To nie jest
jeszcze publiczna produkcja z rzeczywistymi danymi klientów, tylko konfiguracja
pilota na syntetycznych kontach i zleceniach. Nie zostawiamy otwartej rejestracji.

## Hosting

Pojedynczy europejski VPS (na początek ok. 2 vCPU/4 GB RAM do potwierdzenia
pomiarami), Docker Engine + Compose v2, trwałe wolumeny. Należy uzyskać
zgodę na usługę i koszt domeny/serwera. Sam Vercel/Netlify statycznie
hostuje frontend, ale nie cały długotrwały worker i bazę.

## Procedura po uzyskaniu serwera

1. Zabezpiecz dostęp do serwera (klucz SSH, aktualizacje systemu, firewall:
   tylko administracja oraz 80/443). Ustal kopie poza serwerem i próbę
   odtworzenia. Nie wystawiaj portów Postgresa, Redis ani RabbitMQ.
2. Pobierz zatwierdzony commit, zainstaluj Docker Compose v2. Dla nowej
   instalacji uruchom `python3 scripts/init-dev-env.py`; dla istniejącej
   zachowaj dane logowania i zrób backup przed migracją. Nie kopiuj pliku
   `.env` do GitHuba. Podaj domenę jako `OPTIROUTE_DOMAIN` w `.env` i
   ustaw rekord DNS na adres serwera. Dostawcy map/routingu na razie nie
   muszą być konfigurowani, zlecenia działają bez nich.
3. Uruchom (w katalogu repo):
   ```bash
   docker compose -f docker-compose.yml -f compose.online.yml config --quiet
   docker compose -f docker-compose.yml -f compose.online.yml up --build -d
   docker compose -f docker-compose.yml -f compose.online.yml ps
   docker compose -f docker-compose.yml -f compose.online.yml exec auth-service python -m optiroute_core.bootstrap_owner
   ```
   Ostatnie polecenie tworzy osobną firmę i konto właściciela interaktywnie.
   Hasło wpisuje operator na serwerze, nie w czacie ani w historii poleceń.
4. Caddy pobiera i odnawia certyfikat dla domeny po poprawnym DNS i otwartych
   portach. Sprawdź HTTPS, przekierowanie HTTP, brak publicznej rejestracji,
   wejście na login i panel oraz dwa testowe konta różnych firm. Nie
   publikuj linku jako „gotową produkcję” przed próbą.
5. Przy aktualizacji: backup i sprawdzony nowy commit, ponowna migracja
   addytywna, build, weryfikacja i plan powrotu do wcześniejszego obrazu.
   Nie używaj opcji `down -v`.

Etap 1 nie ma jeszcze weryfikacji poczty, mechanizmu resetu hasła, sesji
odnawialnych, pełnego audytu bezpieczeństwa, monitoringu i retencji danych
produkcyjnych. Potrzeba osobnej oceny i konfiguracji przed pierwszym
prawdziwym klientem. W pilocie używaj danych fikcyjnych.
