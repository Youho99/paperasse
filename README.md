# Paperasse

Outil **local, gratuit et open source** pour gérer la paperasse d'une micro-entreprise (auto-entrepreneur) en France :
factures conformes au format **Factur-X**, livre des recettes, déclarations URSSAF, obligations administratives.

Tout tourne sur ton ordinateur. Aucune donnée n'est envoyée nulle part (seule exception : la recherche d'entreprise par SIREN/nom, uniquement quand tu cliques sur « Rechercher », interroge l'annuaire public gratuit recherche-entreprises.api.gouv.fr).

## Fonctionnalités

- **Premiers pas guidés** : tant que le minimum n'est pas renseigné (identité, SIRET, adresse, début d'activité, activité, fréquence de déclaration, banque), seules les pages « Premiers pas », « Mon compte » et « Sauvegarde » sont proposées. Le SIRET suffit à pré-remplir le reste depuis l'annuaire public (nom, adresse, n° de TVA, date de création, activité d'après le code APE). Une sauvegarde peut y être restaurée pour une réinstallation.
- **Clients** : recherche par SIREN, SIRET ou nom dans l'annuaire public pour pré-remplir la fiche.
- **Factures et avoirs**
  - Brouillon → émission → paiement.
  - Numérotation chronologique et sans trou (`2026-001`, `2026-002`…).
  - Une facture émise est **verrouillée**, y compris au niveau de la base de données. Pour la corriger, on fait un **avoir**.
- **PDF Factur-X (profil EN 16931)**
  - Un PDF/A-3 qui contient le XML de la facture, prêt pour la facturation électronique obligatoire de 2027.
  - Le XML est validé contre le schéma officiel à chaque émission.
- **Mentions légales intégrées**
  - EI, SIRET, « TVA non applicable, art. 293 B du CGI », période de réalisation, échéance.
  - Pénalités de retard, indemnité de 40 €, absence d'escompte.
  - SIREN et TVA du client.
- **Factures d'acompte** (Factur-X type 386), créées depuis un devis accepté (ex. 30 %), puis déduites automatiquement de la facture finale.
- **Devis** : numérotation propre (D2026-001), PDF avec zone « Bon pour accord », suivi accepté/refusé/expiré, transformation en facture en un clic.
- **QR code de paiement** (norme SEPA EPC) sur chaque facture : le client scanne avec son appli bancaire, montant et référence pré-remplis.
- **Archivage** : chaque PDF émis est archivé en lecture seule avec son empreinte SHA-256. L'app vérifie qu'il n'a pas été modifié.
- **Import du relevé bancaire (CSV)** : les virements reçus sont rapprochés des factures (montant, numéro, nom du client) ; tu valides et les encaissements sont créés.
- **Livre des recettes** : rempli automatiquement à chaque encaissement, exportable en CSV.
- **URSSAF**
  - Montant à déclarer par mois ou par trimestre, avec la date limite. Aucune déclaration avant le début d'activité ; la première regroupe les premiers mois, jusqu'à la première échéance qui tombe au moins 90 jours après le début (règle de service-public.gouv.fr). La date exacte reste celle affichée dans ton espace URSSAF.
  - Aide au remplissage (« Comment remplir ? » sur le tableau de bord, et sur la page Recettes & URSSAF) : la case du formulaire à remplir (« Montant BIC prestations »…), le montant, les cases à laisser à 0, le total de cotisations attendu et la liste des encaissements de la période.
  - Estimation des cotisations, ACRE comprise (réduction et date de fin calculées depuis la date de début d'activité).
  - Tu marques chaque déclaration comme faite (date et montant facultatifs) : le rappel disparaît du tableau de bord.
- **Facturation récurrente** : par client, une règle du type « tous les mois, facturer 350 € ». L'app le rappelle dans « À faire » et pré-remplit le brouillon ; rien n'est émis ni envoyé automatiquement.
- **Envoi par email** en un clic depuis ton adresse, facture jointe : configure ta messagerie une fois dans « Mon compte → Envoi des emails » (Gmail / Google Workspace, Outlook / Hotmail / Microsoft 365, OVHcloud, Infomaniak, IONOS, Orange, Free, La Poste ou n'importe quel serveur SMTP). Le mot de passe (pour Gmail, un mot de passe d'application) est rangé dans le gestionnaire d'identification de Windows, jamais dans les fichiers de l'app. La facture passe en « envoyée » et la relance est enregistrée automatiquement. Pour Outlook / Microsoft 365, pas de mot de passe : une connexion unique sur la page Microsoft (expérimental, voir « Envoi avec un compte Microsoft »).
  - Sans configuration : brouillon `.eml` avec la facture déjà jointe (Outlook, Thunderbird, Mail…), ou ouverture de Gmail directement sur le compte de ta fiche (texte pré-rempli, PDF à joindre). Le bouton « Ouvrir ma messagerie » (lien `mailto:`) ne peut pas choisir l'expéditeur : il utilise le compte par défaut de l'ordinateur.
- **Relances d'impayés** : relance amiable, deuxième relance, mise en demeure, avec calcul des pénalités de retard (3 × taux d'intérêt légal) et de l'indemnité de 40 €.
- **Suivi des envois** : chaque facture émise reste dans « À faire » tant qu'elle n'est pas marquée comme envoyée.
- **Déclaration de revenus** : la case de la 2042-C-PRO à remplir (5HQ, 5KP…) et le montant à reporter, avec le revenu imposable estimé.
- **Graphiques** : CA encaissé par mois, CA cumulé face au seuil de franchise de TVA, CA par client.
- **Alertes**
  - Seuils de franchise de TVA et plafond micro.
  - CFE.
  - Factures en retard.
  - Inactivité (radiation après 24 mois sans chiffre d'affaires).
- **Checklist des obligations** : plateforme agréée, espace impots.gouv, n° de TVA…
- **Sauvegardes** en un clic : un zip contenant la base et tous les PDF. Restauration possible sur une installation neuve (sans client ni facture).
- **Clôture annuelle** : rapport PDF de l'année (livre des recettes, factures avec empreintes, déclarations) archivé, et encaissements de l'année figés.

## Installation

Il faut Python 3.10 ou plus récent.

```bash
git clone https://github.com/<toi>/paperasse.git
cd paperasse
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac : source .venv/bin/activate)
pip install -r requirements.txt
```

## Lancement

```bash
python -m paperasse
```

Sous Windows, double-clique simplement sur `Paperasse.bat`.

L'app s'ouvre dans le navigateur, sur `http://localhost:8501`.

Au premier lancement, la page **Premiers pas** te guide en quatre étapes (entreprise à partir de ton SIRET,
URSSAF, banque) ; le reste de l'app s'ouvre ensuite. Tu peux aussi y restaurer une sauvegarde. Puis :
1. **Clients** : ajoute un client.
2. **Factures** : crée ta première facture.

## Mises à jour

Si tu as installé Paperasse avec `git clone`, `Paperasse.bat` récupère automatiquement la dernière version
(nouveaux taux, corrections) à chaque lancement. Si l'app reste ouverte plusieurs jours, le tableau de bord
te prévient quand une nouvelle version est publiée. Tes données (`.data/`) ne sont jamais touchées par une
mise à jour ; la base est migrée automatiquement au démarrage.

Pour désactiver la vérification : variable d'environnement `PAPERASSE_NO_UPDATE_CHECK=1`.

## Tes données

Toutes tes données sont dans le dossier caché **`.data/`**, à la racine du projet :

- la base SQLite ;
- les PDF émis ;
- les sauvegardes.

Ce dossier est **ignoré par git** : tes infos personnelles (IBAN, clients, factures) ne partent jamais sur GitHub.

Pour mettre les données ailleurs, définis la variable d'environnement `PAPERASSE_DATA_DIR`.

L'app n'écoute que sur `localhost` : elle n'est pas accessible depuis le réseau. La télémétrie de Streamlit est désactivée (voir `.streamlit/config.toml`).

⚠️ Les factures doivent être conservées **10 ans**. Fais des sauvegardes (page « Sauvegarde ») et copie-les hors de ton PC.

## Envoi avec un compte Microsoft

> ⚠️ **Expérimental** : cette partie n'a pas encore été testée avec un vrai compte Microsoft. Fais un email de test (Mon compte → Envoi des emails) avant de t'en servir pour une facture, et signale tout problème dans une issue.

Microsoft n'accepte plus les mots de passe pour envoyer des emails depuis une application : Paperasse ouvre la page de connexion Microsoft dans ton navigateur, une seule fois, et n'a jamais accès à ton mot de passe. La connexion est gardée dans `.data/microsoft_token.bin`, chiffré pour ta session Windows. Les emails partent par Microsoft Graph et une copie est rangée dans « Éléments envoyés ».

Pour cela, Paperasse doit être déclaré chez Microsoft, ce qui donne un **ID d'application** (pas un secret). Les étapes détaillées s'affichent dans l'app, sous le champ « ID d'application ».

**Qui peut faire cette déclaration ?** Un compte Microsoft 365 **d'entreprise ou d'école**, ou son administrateur. Avec un compte Hotmail / Outlook.com **personnel**, Microsoft refuse (erreur `AADSTS90123`) tant qu'on n'a pas ouvert un compte Azure, qui demande une carte bancaire. Pour une adresse personnelle, le plus simple reste d'envoyer depuis une autre messagerie (Gmail, OVHcloud…) ou d'utiliser les boutons d'envoi manuel.

## Limites connues

- Pensé pour une micro-entreprise **en franchise de TVA**, qui vend des **prestations de services** en euros.
- Les taux et seuils évoluent (chaque semestre ou chaque année). Paperasse te prévient quand un chiffre est à revérifier, et la page « Taux & seuils » donne la marche à suivre et permet de les corriger sans toucher au code.
- Le XML est validé contre le schéma (XSD), mais pas contre les règles métier (schematron). Sans n° de TVA intracommunautaire, la règle EN 16931 `BR-E-02` peut être signalée par une plateforme : demande ce numéro (c'est gratuit) et ajoute-le dans « Mon compte ».
- Paperasse **n'est pas une plateforme agréée**. Pour recevoir (dès 2026) puis émettre (dès 2027) des factures électroniques, il faut s'inscrire sur une plateforme agréée. Les PDF Factur-X générés peuvent y être déposés.

Ceci n'est pas un conseil juridique ou comptable. En cas de doute, vérifie sur urssaf.fr, impots.gouv.fr ou auprès d'un professionnel.

## Développement

Vérifier que les taux et plafonds de `paperasse/rules.py` correspondent aux règles officielles de l'URSSAF
(paquet open source `modele-social`, utilisé par mon-entreprise.urssaf.fr) :

```bash
python scripts/check_rules.py
```

Sur GitHub, ce contrôle tourne tout seul chaque mois (`.github/workflows/check-rules.yml`) et ouvre un ticket
si un chiffre officiel change.

```bash
pip install -r requirements-dev.txt
pytest
```

Structure :

```
app.py                  # entry point (Streamlit navigation)
paperasse/
  db.py                 # SQLite schema + lock triggers
  account.py            # "Mon compte"
  clients.py
  documents.py          # invoices / credit notes lifecycle, numbering, issuing
  render.py             # PDF + Factur-X XML
  ledger.py             # cash-in register, URSSAF periods, alerts
  rules.py              # rates, thresholds, legal texts (update yearly)
  checklist.py, backup.py, validators.py, money.py
  ui/                   # one module per page
tests/
```

## Licence

MIT
