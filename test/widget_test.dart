import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_dotenv/flutter_dotenv.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:photoshare/app.dart';
import 'package:photoshare/screens/session_view.dart';

void main() {
  setUp(() {
    dotenv.testLoad(fileInput: 'API_URL=http://localhost:8000');
  });

  testWidgets('opens the photo upload screen', (tester) async {
    await tester.pumpWidget(const MyApp());
    expect(find.text('Choose Files'), findsOneWidget);
  });

  testWidgets('shows the wrong-password error returned by the session API',
      (tester) async {
    await http.runWithClient(() async {
      await tester.pumpWidget(
        const MaterialApp(home: SessionView(sessionId: 'demo')),
      );
      await tester.enterText(find.byType(TextField).first, 'incorrect');
      await tester.tap(find.text('View Photos'));
      await tester.pumpAndSettle();

      expect(find.textContaining('Incorrect password'), findsOneWidget);
    },
        () => MockClient((request) async {
              if (request.url.path == '/') {
                return http.Response('{}', 200);
              }
              expect(request.method, 'POST');
              expect(request.url.path, '/api/v1/session/demo/auth');
              expect(jsonDecode(request.body), {'password': 'incorrect'});
              return http.Response('{"detail":"Incorrect password"}', 401);
            }));
  });
}
