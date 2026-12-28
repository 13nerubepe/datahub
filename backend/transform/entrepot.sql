-- Transformation de la zone brute (raw_*) vers le modèle de l'entrepôt.
-- Écrit pour fonctionner sous PostgreSQL et SQLite.
-- C'est ce fichier qu'il faut adapter quand on branche de vraies sources.

-- 1. Clients : rapprochés entre les deux sources grâce à l'email pseudonymisé.
--    Sans email, chaque fiche reste un client distinct.
INSERT INTO corr_client (source, id_source, cle_client, ville)
SELECT 'boutique', id, COALESCE(email, 'boutique-' || id), NULLIF(TRIM(ville), '') FROM raw_boutique_clients
UNION ALL
SELECT 'magasin', num_carte, COALESCE(mail, 'magasin-' || num_carte), NULLIF(TRIM(localite), '') FROM raw_magasin_porteurs_carte;

INSERT INTO dim_client (id_client, cle_client, ville, canaux) VALUES (0, 'inconnu', NULL, 'inconnu');

INSERT INTO dim_client (id_client, cle_client, ville, canaux)
SELECT ROW_NUMBER() OVER (ORDER BY cle_client), cle_client,
       COALESCE(MAX(CASE WHEN source = 'boutique' THEN ville END), MAX(ville)),
       CASE WHEN COUNT(DISTINCT source) = 2 THEN 'boutique et magasin' ELSE MAX(source) END
FROM corr_client
GROUP BY cle_client;

-- 2. Produits : « LIV-001 » en boutique et « liv001 » en magasin sont le même article.
INSERT INTO dim_produit (id_produit, reference, nom, categorie)
SELECT ROW_NUMBER() OVER (ORDER BY reference), reference, COALESCE(MAX(nom_boutique), MAX(nom_magasin)), MAX(categorie)
FROM (
    SELECT UPPER(REPLACE(TRIM(sku), '-', '')) AS reference, nom AS nom_boutique, NULL AS nom_magasin, categorie FROM raw_boutique_produits
    UNION ALL
    SELECT UPPER(REPLACE(TRIM(code), '-', '')), NULL, designation, NULL FROM raw_magasin_articles
) p
GROUP BY reference;

-- 3. Ventes en ligne : une ligne par article commandé, sans les commandes annulées.
INSERT INTO fait_ventes (id_vente, id_date, id_client, id_produit, canal, quantite, montant)
SELECT 'boutique-' || l.id,
       CAST(REPLACE(SUBSTR(CAST(c.creee_le AS TEXT), 1, 10), '-', '') AS INTEGER),
       COALESCE(d.id_client, 0), p.id_produit, 'boutique', l.quantite, l.quantite * l.prix_unitaire
FROM raw_boutique_lignes_commande l
JOIN raw_boutique_commandes c ON c.id = l.commande_id
JOIN raw_boutique_produits rp ON rp.id = l.produit_id
JOIN dim_produit p ON p.reference = UPPER(REPLACE(TRIM(rp.sku), '-', ''))
LEFT JOIN corr_client k ON k.source = 'boutique' AND k.id_source = c.client_id
LEFT JOIN dim_client d ON d.cle_client = k.cle_client
WHERE c.statut <> 'annulee';

-- 4. Ventes en magasin : dates en texte JJ/MM/AAAA et montants en centimes.
INSERT INTO fait_ventes (id_vente, id_date, id_client, id_produit, canal, quantite, montant)
SELECT 'magasin-' || t.id,
       CAST(SUBSTR(t.date_vente, 7, 4) || SUBSTR(t.date_vente, 4, 2) || SUBSTR(t.date_vente, 1, 2) AS INTEGER),
       COALESCE(d.id_client, 0), p.id_produit, 'magasin', t.qte, t.total_centimes / 100.0
FROM raw_magasin_tickets t
JOIN dim_produit p ON p.reference = UPPER(REPLACE(TRIM(t.code_article), '-', ''))
LEFT JOIN corr_client k ON k.source = 'magasin' AND k.id_source = t.num_carte
LEFT JOIN dim_client d ON d.cle_client = k.cle_client;

-- 5. Objectifs mensuels du fichier CSV.
INSERT INTO fait_objectifs (mois, objectif)
SELECT TRIM(mois), CAST(REPLACE(REPLACE(objectif, ' ', ''), ',', '.') AS NUMERIC) FROM raw_objectifs;
