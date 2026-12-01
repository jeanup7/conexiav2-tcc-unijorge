import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:teste_app/theme/app_theme.dart';
import 'package:teste_app/theme/design_tokens.dart';
import 'package:teste_app/widgets/discovery_badge.dart';

double contrast(Color a, Color b) =>
    (max(a.computeLuminance(), b.computeLuminance()) + .05) /
    (min(a.computeLuminance(), b.computeLuminance()) + .05);

void main() {
  for (final brightness in Brightness.values) {
    test('semantic text contrast and touch targets in $brightness', () {
      final theme = conexiaTheme(brightness: brightness);
      final c = theme.colorScheme;
      final pairs = [
        (c.onSurface, c.surface),
        (c.onSurface, c.surfaceContainer),
        (c.onSurfaceVariant, c.surface),
        (c.onSurfaceVariant, c.primaryContainer),
        (c.primary, c.surface),
        (c.onPrimary, c.primary),
        (c.onPrimaryContainer, c.primaryContainer),
        (c.onSecondaryContainer, c.secondaryContainer),
        (c.onTertiaryContainer, c.tertiaryContainer),
        (c.error, c.surface),
      ];
      for (final pair in pairs) {
        expect(
          contrast(pair.$1, pair.$2),
          greaterThanOrEqualTo(4.5),
          reason: '$brightness: $pair',
        );
      }
      expect(contrast(c.outline, c.surfaceContainer), greaterThanOrEqualTo(3));
      expect(
        theme.filledButtonTheme.style!.minimumSize!.resolve({})!.height,
        greaterThanOrEqualTo(48),
      );
      expect(
        theme.iconButtonTheme.style!.minimumSize!.resolve({})!.width,
        greaterThanOrEqualTo(48),
      );
    });
    testWidgets(
      'pastel categories remain readable with large text in $brightness',
      (tester) async {
        tester.view.physicalSize = const Size(320, 720);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        await tester.pumpWidget(
          MaterialApp(
            theme: conexiaTheme(brightness: brightness),
            home: Builder(
              builder: (context) {
                for (final accent in ConexiaAccent.values) {
                  expect(
                    contrast(accent.ink(context), accent.surface(context)),
                    greaterThanOrEqualTo(4.5),
                  );
                }
                return MediaQuery(
                  data: const MediaQueryData(
                    textScaler: TextScaler.linear(2),
                    disableAnimations: true,
                  ),
                  child: Scaffold(
                    body: SingleChildScrollView(
                      child: Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: [
                          for (final accent in ConexiaAccent.values)
                            DiscoveryBadge(
                              label: 'Descobertas e aprendizado',
                              accent: accent,
                            ),
                        ],
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull);
        expect(find.text('Descobertas e aprendizado'), findsNWidgets(5));
      },
    );
  }
}
