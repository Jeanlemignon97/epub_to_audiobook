# Client Dart de la bibliothèque privée

Depuis `commercial/`, avec l’environnement Python 3.11 de l’API et Dart 3.11.0, exécuter ces commandes en CI et avant la première compilation du client.

```sh
.venv/bin/python contract.py
git diff --exit-code -- openapi.json
cd dart
dart pub get --enforce-lockfile
python3 generate.py
dart format --output=none --set-exit-if-changed lib test
dart analyze
dart test
```

Le générateur lit le sous-ensemble OpenAPI 3.1 de ce service et produit `lib/reader.g.dart` localement. Les tests utilisent un transport HTTP en mémoire. Le webhook Stripe est réservé au serveur. Les choix de produit, thème et statut restent des chaînes contrôlées par l’API.

Ajouter ce dossier comme dépendance locale `reader_api` dans le futur client Flutter. Utiliser un préfixe d’import pour éviter les conflits avec `Text` et `State`. L’origine désigne la racine du service. En mode local, omettre `accessToken`.

```dart
import 'package:http/http.dart' as http;
import 'package:reader_api/reader.dart' as reader;

Future<List<reader.Book>> books(Uri origin, Future<String?> Function() token) async {
  final client = http.Client();
  try {
    final api = reader.ReaderApi(origin, client, accessToken: token);
    return await api.library();
  } finally {
    client.close();
  }
}
```

Le rappel fournit le jeton Supabase courant sans préfixe à chaque requête. La lecture native utilise directement ce jeton. `api.audio(id: id, index: 0, range: 'bytes=0-4095')` renvoie les octets demandés en mémoire. Le corps d’une erreur `ApiException` peut contenir des données privées.

## Reprise dans une future application Flutter

La couche de données conserve un UUID par action en attente avec l’identifiant du compte et les paramètres. Elle injecte `ReaderApi` et transmet cet UUID dans `idempotencyKey` pour `upload`, `preview`, `convert` et `portal`. Pour `checkout`, le champ est `Purchase.requestId`. Après une interruption, réutiliser la clé et les données de l’action initiale. Un nouvel achat explicite nécessite une nouvelle clé. Voir les [durées et règles de reprise](../PLAN.md#reprise-après-une-réponse-perdue).

Le test `test/service_test.dart` démarre une API FastAPI locale isolée avec un dossier temporaire si l’environnement Python existe. Il envoie en double un EPUB, une commande simulée et une conversion, puis vérifie la bibliothèque et les deux soldes. Il ne contacte aucun service vocal distant.
