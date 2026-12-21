# BuildBoard

**BuildBoard** to społecznościowa platforma internetowa dla entuzjastów składania komputerów PC, łącząca forum dyskusyjne, katalog gotowych konfiguracji, publiczną bazę podzespołów z aktualnymi cenami w polskich sklepach oraz inteligentny kalkulator zestawów wspierany przez modele Google Gemini.

## O czym jest projekt?

Projekt rozwiązuje problem rozproszonej wiedzy przy dobieraniu i kupowaniu części komputerowych w Polsce. Zamiast ręcznie przeszukiwać różne sklepy, sprawdzać kompatybilność i pytać na osobnych forach, użytkownicy otrzymują jedno miejsce, w którym mogą:

- przeglądać i porównywać realne oferty podzespołów z polskich sklepów (**x-kom**, **Morele**, **MediaMarkt**),
- automatycznie dobierać zoptymalizowany zestaw PC pod konkretny budżet w PLN i zastosowanie dzięki agentowi AI,
- publikować własne zestawy, oceniać konfiguracje innych i dyskutować na forum,
- zdobywać punkty doświadczenia (XP), poziomy, odznaki (_flairy_) oraz prowizje afiliacyjne (śledzone jednocześnie w **tokenach** i **PLN**), gdy inni użytkownicy kupią podzespoły polecane w ich zestawach.

## Główne funkcjonalności

### Forum społecznościowe

- Wątki dyskusyjne podzielone na kategorie tematyczne, z możliwością przypinania, blokowania, wyszukiwania oraz zagnieżdżonych odpowiedzi.
- Tworzenie nowych kategorii przez użytkowników z automatyczną weryfikacją AI pod kątem bezpieczeństwa, zgodności z tematyką PC oraz wykrywania duplikatów.
- Automatyczna filtracja i moderacja treści wspierana przez agentów AI.

### Zestawy komputerowe i program afiliacyjny

- Kreator zestawów PC z doborem podzespołów z bazy (oraz możliwością dodania własnych części i galerii zdjęć).
- Oceny gwiazdkowe, komentarze, licznik wyświetleń i podsumowanie kosztów zestawu.
- Śledzenie kliknięć linków afiliacyjnych (`subid`) przypisanych do konkretnego zestawu i jego autora — prowizja naliczana jest jednocześnie w **tokenach** i **PLN**, a użytkownik sam wybiera w profilu preferowaną jednostkę wyświetlania.

### Publiczna baza podzespołów i porównywarka

- Katalog komponentów: CPU, GPU, płyty główne, RAM, dyski, zasilacze, obudowy, chłodzenie z historią cen, dostępnością, specyfikacjami technicznymi, kodami producenta, numerami EAN, galeriami zdjęć oraz ocenami społeczności i sklepów.
- Grupowanie pokrewnych wariantów (np. różne pojemności RAM/SSD lub wersje pamięci GPU) w ramach jednej serii produktów z możliwością szybkiego przełączania wariantów na stronie części.
- Porównywarka podzespołów zestawiająca parametry techniczne, ceny i oceny obok siebie.
- Zgłaszanie brakujących komponentów do administratorów.

### Kalkulator zestawów AI

- Dobór pełnej, kompatybilnej konfiguracji komputerowej na podstawie budżetu w PLN, przeznaczenia (_gaming_, _workstation_, _streaming_, _office_, _budget_) oraz dodatkowych preferencji.
- Strumieniowanie postępu pracy i procesu rozumowania modelu na żywo przez **Server-Sent Events (SSE)** oraz zapisywanie historii wygenerowanych propozycji.

### Profile, grywalizacja i powiadomienia

- System XP, poziomów, odznak (_flairs_), rankingu społeczności (_Leaderboard_) oraz historii aktywności.
- Centrum powiadomień (nowe odpowiedzi, komentarze, oceny, awanse poziomów, prowizje, działania moderacyjne) z konfiguracją preferencji użytkownika.

## Agenci AI i pobieranie danych

Część backendowa zawiera zestaw autonomicznych agentów opartych na `google-genai`:

- **PartsFetchAgent** — asynchronicznie (`aiohttp` + `BeautifulSoup4`) pobiera oferty z polskich sklepów (x-kom, Morele, MediaMarkt), normalizuje dane i specyfikacje z użyciem LLM, wzbogaca karty produktów oraz wykonuje deduplikację i grupowanie wariantów między sklepami.
- **CalculatorAgent** — analizuje realny katalog dostępnych ofert i proponuje zestaw mieszczący się w budżecie.
- **ReflinkAgent** — generuje i weryfikuje linki afiliacyjne dla ofert sklepowych.
- **Filtration / Moderation / Notification Agents** — dbają o jakość treści na forum i w komentarzach oraz obsługują powiadomienia.

Pobieranie danych ze sklepów uruchamiane jest przez niezależny skrypt harmonogramu `backend/run_scheduler.py` (z blokadą pojedynczej instancji).

## Stack technologiczny

- **Backend:** Python 3.13+, Django 6, Django REST Framework, `aiohttp`, `beautifulsoup4`, `google-genai`, `uv`
- **Frontend:** Angular 19 (standalone components + Signals), TypeScript, Tailwind CSS 4, Vite (`@analogjs/vite-plugin-angular`)
- **Baza danych:** SQLite (środowisko deweloperskie) / wsparcie dla konfiguracji produkcyjnej Django

## Struktura repozytorium

```text
buildboard/
├── backend/                # API Django REST Framework, modele, agenci AI i crawler sklepów
│   ├── accounts/           # Użytkownicy, profile, XP, flairy, prowizje (tokeny / PLN)
│   ├── agents/             # Agenci AI, parsery sklepów (x-kom, Morele, MediaMarkt), deduplikator, scheduler
│   ├── builds/             # Zestawy PC, oceny, komentarze, zdjęcia
│   ├── calculator/         # Kalkulator zestawów AI ze strumieniowaniem SSE
│   ├── forum/              # Kategorie, wątki, posty i moderacja AI
│   ├── moderation/         # Narzędzia i logi moderacyjne
│   ├── notifications/      # Powiadomienia i preferencje
│   ├── parts/              # Baza podzespołów, oferty, historia cen, reflinki, recenzje
│   └── run_scheduler.py    # Samodzielny worker/harmonogram do okresowego uruchamiania agentów
└── frontend/               # Aplikacja SPA w Angular 19 + Tailwind CSS
```

## Licencja

Projekt udostępniany na warunkach licencji zawartej w pliku [LICENSE](LICENSE).
