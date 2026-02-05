# FBA Dosyłki (Restock Planner)

## Uruchomienie
1. Zainstaluj zależności:
   ```bash
   pip install -r requirements.txt
   ```
2. Odpal aplikację:
   ```bash
   streamlit run app.py
   ```

## Użycie
- Wgraj 1–3 pliki: Restock report + Business Report + Inventory snapshot.
- Ustaw parametry (lead time, bufor, target days).
- Pobierz wynik jako CSV/XLSX.

## Wskazówki
- Restock report zwykle jest TAB (txt). Aplikacja wykrywa separator.
- Jeśli masz wiele krajów w Restock, możesz filtrować po Country (DE/GB/PL...).
