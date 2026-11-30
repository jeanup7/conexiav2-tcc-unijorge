import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:teste_app/core/api_client.dart';
import 'package:teste_app/screens/login_screen.dart';
import 'package:teste_app/state/app_state.dart';
import 'package:teste_app/widgets/common.dart';
import 'package:teste_app/widgets/social/profile_heading.dart';
import 'package:teste_app/theme/app_theme.dart';

void main() {
  testWidgets('demo selector fills email without publishing a password', (
    tester,
  ) async {
    final state = AppState(
      api: ApiClient(
        client: MockClient((request) async {
          expect(request.url.path, '/demo/accounts');
          return http.Response(
            jsonEncode({
              'items': [
                {
                  'name': 'Conta fictícia',
                  'email': 'demo@example.com',
                  'isDemo': true,
                  'role': 'Administrador',
                  'scenario': 'Moderação e verificação',
                },
              ],
            }),
            200,
          );
        }),
      ),
    );
    addTearDown(state.dispose);
    await tester.pumpWidget(
      AppScope(
        state: state,
        child: MaterialApp(theme: conexiaTheme(), home: const LoginScreen()),
      ),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Acesso Rápido Demo'));
    await tester.tap(find.text('Acesso Rápido Demo'));
    await tester.pumpAndSettle();
    expect(find.text('Contas de demonstração'), findsOneWidget);
    expect(find.textContaining('Administrador'), findsOneWidget);
    await tester.tap(find.text('Conta fictícia'));
    await tester.pumpAndSettle();
    expect(find.text('demo@example.com'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final brightness in Brightness.values) {
    testWidgets('demo badge fits large text in $brightness', (tester) async {
      tester.view.physicalSize = const Size(390, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final content = MediaQuery(
        data: const MediaQueryData(textScaler: TextScaler.linear(2)),
        child: const Padding(
          padding: EdgeInsets.all(20),
          child: ProfileHeading(
            name: 'Perfil demonstrativo',
            bio: 'Conta fictícia para testes.',
            private: true,
            isDemo: true,
            count: 4,
          ),
        ),
      );
      await tester.pumpWidget(
        MaterialApp(
          theme: conexiaTheme(brightness: brightness),
          home: Scaffold(
            body: SafeArea(child: SingleChildScrollView(child: content)),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Demo'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
