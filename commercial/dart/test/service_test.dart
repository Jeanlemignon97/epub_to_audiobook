import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:reader_api/reader.dart';
import 'package:test/test.dart';

void main() {
  final python = File('../.venv/bin/python').absolute;
  test(
    'Dart against an isolated FastAPI server: replay each paid action',
    () async {
      final folder = await Directory.systemTemp.createTemp('reader-api-');
      addTearDown(() => folder.delete(recursive: true));
      final server = await Process.start(
        python.path,
        [
          '-m',
          'uvicorn',
          'app.main:app',
          '--host',
          '127.0.0.1',
          '--port',
          '0',
          '--no-access-log',
        ],
        workingDirectory: '..',
        environment: {
          'MODE': 'local',
          'PERSONAL_EDGE': '0',
          'DATABASE_URL': '',
          'DATA_DIR': folder.path,
        },
      );
      final url = Completer<Uri>();
      server.stdout.drain<void>();
      server.stderr
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          .listen(
            (line) {
              final match = RegExp(
                r'http://127\.0\.0\.1:[0-9]+',
              ).firstMatch(line);
              if (!url.isCompleted && match != null)
                url.complete(Uri.parse(match[0]!));
            },
            onDone: () {
              if (!url.isCompleted)
                url.completeError(StateError('Server startup failed'));
            },
          );
      addTearDown(() async {
        server.kill();
        await server.exitCode.timeout(
          const Duration(seconds: 10),
          onTimeout: () {
            server.kill(ProcessSignal.sigkill);
            return server.exitCode;
          },
        );
      });
      final httpClient = http.Client();
      addTearDown(httpClient.close);
      final api = ReaderApi(
        await url.future.timeout(const Duration(seconds: 15)),
        httpClient,
      );
      final status = await api.account();
      expect(status.local, isTrue);
      expect(status.monthlyAllowance, 400000);
      expect(status.topups.first.cents, 499);
      final file = await File('../web/public/traversee.epub').readAsBytes();
      Future<Book> upload() => api.upload(
        file: file,
        idempotencyKey: '12765001-13d8-4586-beaf-050e336053ca',
      );
      final copies = await Future.wait([upload(), upload()]);
      expect(copies.first.id, copies.last.id);
      expect(await api.library(), hasLength(1));
      const purchase = Purchase(
        product: 'azure',
        requestId: 'eed2088a-8303-498d-a038-6d2162a16833',
      );
      await Future.wait([
        api.checkout(body: purchase),
        api.checkout(body: purchase),
      ]);
      expect((await api.account()).azureAvailable, status.azurePack);
      final voice = (await api.voices()).first;
      expect(voice.requiresAzure, isFalse);
      Future<Book> convert() => api.convert(
        id: copies.first.id,
        idempotencyKey: '39b75dae-83f1-4279-901f-b22712619f32',
        body: Convert(voice: voice.id, start: 0, end: 0),
      );
      await Future.wait([convert(), convert()]);
      final remaining = await api.account();
      expect(
        remaining.available,
        status.monthlyAllowance - copies.first.chapters.first.characters,
      );
      expect(remaining.azureAvailable, status.azurePack);
    },
    skip: python.existsSync()
        ? false
        : 'Install the Python API in commercial/.venv',
  );
}
