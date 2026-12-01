import 'package:flutter/material.dart';

import '../../theme/design_tokens.dart';

/// Shared bottom navigation for authenticated and preview screens.
class ConexiaCompass extends StatelessWidget {
  const ConexiaCompass({
    super.key,
    required this.selectedIndex,
    required this.onDestinationSelected,
    required this.destinations,
  });
  final int selectedIndex;
  final ValueChanged<int> onDestinationSelected;
  final List<NavigationDestination> destinations;
  @override
  Widget build(BuildContext context) => NavigationBar(
    selectedIndex: selectedIndex,
    onDestinationSelected: onDestinationSelected,
    destinations: List.generate(destinations.length, (index) {
      final destination = destinations[index];
      final accent = [
        ConexiaAccent.rose,
        ConexiaAccent.sun,
        ConexiaAccent.sky,
        ConexiaAccent.lilac,
      ][index % 4];
      Widget decorate(Widget icon) => AnimatedScale(
        scale: selectedIndex == index ? 1.05 : 1,
        duration: ConexiaMotion.duration(context, 180),
        child: DecoratedBox(
          decoration: BoxDecoration(
            color: accent.surface(context),
            borderRadius: BorderRadius.circular(14),
          ),
          child: Padding(
            padding: const EdgeInsets.all(7),
            child: IconTheme(
              data: IconThemeData(color: accent.ink(context), size: 24),
              child: icon,
            ),
          ),
        ),
      );
      return NavigationDestination(
        icon: decorate(destination.icon),
        selectedIcon: decorate(destination.selectedIcon ?? destination.icon),
        label: destination.label,
        tooltip: destination.tooltip,
        enabled: destination.enabled,
      );
    }),
  );
}
