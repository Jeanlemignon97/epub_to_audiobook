import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

part 'reader.g.dart';

/// Error response body, potentially containing private user data.
final class ApiException implements Exception {
  final int statusCode;
  final String body;

  final int? retryAfterSeconds;
  final bool commandFailed;

  const ApiException(
    this.statusCode,
    this.body, {
    this.retryAfterSeconds,
    this.commandFailed = false,
  });

  @override
  String toString() => 'API HTTP $statusCode';
}

/// Uses the current session on each request. The caller owns [client].
final class ReaderApi {
  final Uri origin;
  final http.Client client;
  final Future<String?> Function()? accessToken;

  ReaderApi(this.origin, this.client, {this.accessToken});

  Future<Uint8List> _send(
    String method,
    String path, {
    Object? body,
    Uint8List? file,
    String? range,
    String? idempotencyKey,
  }) async {
    final url = origin.resolve(path);
    final http.BaseRequest request;
    if (file != null) {
      request = http.MultipartRequest(method, url)
        ..files.add(
          http.MultipartFile.fromBytes('file', file, filename: 'book.epub'),
        );
    } else {
      final json = http.Request(method, url);
      if (body != null) {
        json.headers['Content-Type'] = 'application/json';
        json.bodyBytes = utf8.encode(jsonEncode(body));
      }
      request = json;
    }
    request.followRedirects = false;
    final token = await accessToken?.call();
    if (token != null) {
      request.headers['Authorization'] = 'Bearer $token';
    }
    if (idempotencyKey != null) {
      request.headers['Idempotency-Key'] = idempotencyKey;
    }
    if (range != null) {
      request.headers['Range'] = range;
    }
    final response = await http.Response.fromStream(await client.send(request));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw ApiException(
        response.statusCode,
        utf8.decode(response.bodyBytes, allowMalformed: true),
        retryAfterSeconds: int.tryParse(response.headers['retry-after'] ?? ''),
        commandFailed: response.headers['idempotency-status'] == 'failed',
      );
    }
    return response.bodyBytes;
  }
}
