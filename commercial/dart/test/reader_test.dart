import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:reader_api/reader.dart';
import 'package:test/test.dart';

void main() {
  const key = 'defb6ddb-c7cc-4296-a42f-8ae6f76a90b9';
  final origin = Uri.parse('https://reader.invalid/');
  final book = {
    'id': 'b',
    'title': 'L’été',
    'author': 'Zoé',
    'cover': false,
    'error': null,
    'eta': null,
    'progress': 100,
    'status': 'ready',
    'voice': 'fr',
    'chapters': [
      {'title': 'Été', 'characters': 3, 'duration': 1.2, 'ready': true},
    ],
    'state': {
      'chapter': 0,
      'position': 1,
      'favorite': true,
      'bookmarks': [
        {'chapter': 0, 'position': 0.1},
      ],
    },
  };

  test('A conversion retry sends the same authenticated command', () async {
    var count = 0;
    final client = MockClient((req) async {
      expect(req.headers['Idempotency-Key'], key);
      expect(req.headers['Authorization'], 'Bearer token');
      expect(req.url.path, '/api/v1/books/b/convert');
      expect(jsonDecode(req.body)['voice'], 'fr-FR-Wavenet-G');
      if (++count == 1) throw http.ClientException('Interrupted');
      return http.Response.bytes(utf8.encode(jsonEncode(book)), 200);
    });
    final api = ReaderApi(origin, client, accessToken: () async => 'token');
    Future<Book> send() => api.convert(
      id: 'b',
      idempotencyKey: key,
      body: Convert(voice: 'fr-FR-Wavenet-G', start: 0, end: 0),
    );
    await expectLater(send(), throwsA(isA<http.ClientException>()));
    expect((await send()).id, 'b');
    expect(count, 2);
    client.close();
  });

  test('Retry guidance distinguishes in-flight and failed previews', () async {
    var count = 0;
    final api = ReaderApi(
      origin,
      MockClient((req) async {
        expect(req.headers['Idempotency-Key'], key);
        if (++count == 1)
          return http.Response('', 409, headers: {'retry-after': '2'});
        return http.Response(
          '',
          503,
          headers: {'idempotency-status': 'failed'},
        );
      }),
    );
    Future<Uint8List> send() => api.preview(
      id: 'b',
      idempotencyKey: key,
      body: Preview(voice: 'fr-FR-Wavenet-G', chapter: 0),
    );
    await expectLater(
      send(),
      throwsA(
        isA<ApiException>().having((e) => e.retryAfterSeconds, 'delay', 2),
      ),
    );
    await expectLater(
      send(),
      throwsA(
        isA<ApiException>().having((e) => e.commandFailed, 'finished', true),
      ),
    );
  });

  test('Multipart file, typed library, playback state and logout', () async {
    final client = MockClient((req) async {
      final result = utf8.encode(jsonEncode(book));
      switch ('${req.method} ${req.url.path}') {
        case 'POST /api/v1/books':
          expect(req.headers['Idempotency-Key'], key);
          expect(
            req.headers['content-type'],
            startsWith('multipart/form-data;'),
          );
          expect(
            latin1.decode(req.bodyBytes),
            contains('name="file"; filename="book.epub"'),
          );
          expect(latin1.decode(req.bodyBytes), contains('PKÿ'));
          return http.Response.bytes(result, 200);
        case 'GET /api/v1/books':
          return http.Response.bytes(utf8.encode(jsonEncode([book])), 200);
        case 'PUT /api/v1/books/b/state':
          expect(jsonDecode(req.body), book['state']);
          return http.Response.bytes(result, 200);
        case 'DELETE /api/v1/session':
          return http.Response('', 204);
        default:
          fail(req.toString());
      }
    });
    final api = ReaderApi(origin, client);
    final uploaded = await api.upload(
      idempotencyKey: key,
      file: Uint8List.fromList([80, 75, 255]),
    );
    expect(uploaded.title, 'L’été');
    final record = (await api.library()).single;
    expect(record.chapters.single.voice, isNull);
    expect(record.chapters.single.duration, 1.2);
    final saved = await api.saveState(id: record.id, body: record.state);
    expect(saved.state.bookmarks.single.position, .1);
    await api.closeMedia();
  });

  test('Binary range, token refresh and API error details', () async {
    var count = 0;
    final api = ReaderApi(
      origin,
      MockClient((req) async {
        expect(req.headers['authorization'], 'Bearer token$count');
        if (count == 1) {
          expect(req.url.path, '/api/v1/books/b%20c/chapters/2/audio');
          expect(req.headers['range'], 'bytes=0-1');
          return http.Response.bytes([255, 0], 206);
        }
        expect(req.url.path, '/api/v1/checkout');
        expect(jsonDecode(req.body), {
          'request_id': '123e4567-e89b-12d3-a456-426614174000',
          'product': '200',
        });
        return http.Response.bytes(utf8.encode('Accès privé'), 403);
      }),
      accessToken: () async => 'token${++count}',
    );
    expect(await api.audio(id: 'b c', index: 2, range: 'bytes=0-1'), [255, 0]);
    await expectLater(
      api.checkout(
        body: const Purchase(
          product: '200',
          requestId: '123e4567-e89b-12d3-a456-426614174000',
        ),
      ),
      throwsA(
        isA<ApiException>()
            .having((e) => e.statusCode, 'code', 403)
            .having((e) => e.body, 'body', 'Accès privé'),
      ),
    );
    expect(count, 2);
  });
}
