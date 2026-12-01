import 'package:flutter/material.dart';

abstract final class ConexiaColors {
  static const brand = Color(0xFF963B65);
  static const ink = Color(0xFF352634);
  static const muted = Color(0xFF6D5968);
  static const canvas = Color(0xFFFFFAF7);
  static const line = Color(0xFFE8D6DF);
  static const rose = Color(0xFFFBE0E9);
  static const lavender = Color(0xFFEEE4FA);
  static const sky = Color(0xFFDFEFFC);
  static const sun = Color(0xFFFFF0C7);
  static const mint = Color(0xFFDFF3EB);
  static const green = Color(0xFF245D4F);
  static const danger = Color(0xFFAE2944);
  static const hero = LinearGradient(
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
    colors: [rose, canvas, lavender],
  );
  static const shadow = [
    BoxShadow(color: Color(0x0C713A59), blurRadius: 24, offset: Offset(0, 8)),
  ];
}

/// Pastel surfaces paired with readable inks, in both appearances.
enum ConexiaAccent {
  rose,
  sky,
  sun,
  mint,
  lilac;

  static ConexiaAccent category(String category) => switch (category) {
    'education' => sky,
    'sports' => mint,
    'games' => sun,
    'music' || 'anime' => lilac,
    _ => rose,
  };

  IconData get icon => switch (this) {
    rose => Icons.palette_rounded,
    sky => Icons.auto_stories_rounded,
    sun => Icons.light_mode_rounded,
    mint => Icons.eco_rounded,
    lilac => Icons.auto_awesome_rounded,
  };

  Color surface(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return switch (this) {
      rose => dark ? const Color(0xFF543144) : ConexiaColors.rose,
      sky => dark ? const Color(0xFF253D50) : ConexiaColors.sky,
      sun => dark ? const Color(0xFF493D25) : ConexiaColors.sun,
      mint => dark ? const Color(0xFF254238) : ConexiaColors.mint,
      lilac => dark ? const Color(0xFF3E3153) : ConexiaColors.lavender,
    };
  }

  Color ink(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return switch (this) {
      rose => dark ? const Color(0xFFFFC3D9) : ConexiaColors.brand,
      sky => dark ? const Color(0xFFB8DDF9) : const Color(0xFF285575),
      sun => dark ? const Color(0xFFFFE6A6) : const Color(0xFF725220),
      mint => dark ? const Color(0xFFAFE1CC) : ConexiaColors.green,
      lilac => dark ? const Color(0xFFDDC5FC) : const Color(0xFF654780),
    };
  }
}

abstract final class ConexiaMotion {
  static Duration duration(BuildContext context, [int milliseconds = 200]) =>
      MediaQuery.disableAnimationsOf(context)
      ? Duration.zero
      : Duration(milliseconds: milliseconds);
}

class ConexiaPalette {
  ConexiaPalette.of(BuildContext context)
    : scheme = Theme.of(context).colorScheme;
  final ColorScheme scheme;
  Color get background => scheme.surface;
  Color get surface => scheme.surfaceContainer;
  Color get text => scheme.onSurface;
  Color get muted => scheme.onSurfaceVariant;
  Color get primary => scheme.primary;
  Color get line => scheme.outlineVariant;
  Color get tinted => scheme.primaryContainer;
  Color get positive => scheme.tertiary;
  Color get positiveSurface => scheme.tertiaryContainer;
  Color get danger => scheme.error;
  Gradient get hero =>
      LinearGradient(colors: [scheme.primaryContainer, scheme.surface]);
}
