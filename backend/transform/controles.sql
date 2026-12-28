-- Contrôles qualité : chaque requête compte des anomalies et doit renvoyer 0.
-- Sinon la synchronisation est annulée et l'entrepôt garde sa version précédente.

-- Toutes les lignes de commande non annulées sont dans les ventes
SELECT (SELECT COUNT(*) FROM raw_boutique_lignes_commande l LEFT JOIN raw_boutique_commandes c ON c.id = l.commande_id WHERE c.id IS NULL OR c.statut <> 'annulee')
     - (SELECT COUNT(*) FROM fait_ventes WHERE canal = 'boutique');

-- Tous les tickets de caisse sont dans les ventes
SELECT (SELECT COUNT(*) FROM raw_magasin_tickets) - (SELECT COUNT(*) FROM fait_ventes WHERE canal = 'magasin');

-- Toutes les dates de vente sont valides
SELECT COUNT(*) FROM fait_ventes v LEFT JOIN dim_date d ON d.id_date = v.id_date WHERE d.id_date IS NULL;
