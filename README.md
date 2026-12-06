# Basketball Analytics
1. Δημιούργησε repository στο GitHub και ανέβασε όλα τα αρχεία, μαζί με τον κρυφό φάκελο .github/workflows.
2. Actions → Update basketball data → Run workflow. Ενεργοποίησε Actions αν ζητηθεί. Το workflow χρειάζεται δικαίωμα εγγραφής στο repository.
3. Στο share.streamlit.io δημιούργησε εφαρμογή με entrypoint app.py και Python 3.11.
4. Άνοιξε τον σύνδεσμο από Chrome Android.
Το cron εκτελείται στις 00:17, 06:17, 12:17, 18:17 UTC, με πιθανές καθυστερήσεις GitHub. Οι αποτυχημένες πηγές εμφανίζονται στην κατάσταση πηγών και διατηρούνται τα προηγούμενα αρχεία.
Το μοντέλο χρησιμοποιεί μόνο ιστορικά αποτελέσματα ESPN/EuroLeague, όχι τους πίνακες παικτών ή Hack a Stat. Οι τελευταίοι συλλέγονται ξεχωριστά. Οι συνδέσεις δεν έχουν δοκιμαστεί ζωντανά, ιδίως το σχήμα EuroLeague και οι δυναμικοί πίνακες Hack a Stat. Δεν υπάρχει backtesting, βαθμονόμηση, τραυματισμοί ή player props. Οι γραμμές handicap/total είναι υποθετικές, όχι αποδόσεις εταιρειών.
