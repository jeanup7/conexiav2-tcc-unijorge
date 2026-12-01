import 'package:flutter/material.dart';

import '../theme/design_tokens.dart';

/// Color always accompanies an icon and readable label; it is never the only cue.
class DiscoveryBadge extends StatelessWidget {
  const DiscoveryBadge({
    super.key,
    required this.label,
    this.accent = ConexiaAccent.rose,
    this.icon,
  });
  final String label;
  final ConexiaAccent accent;
  final IconData? icon;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
    decoration: BoxDecoration(
      color: accent.surface(context),
      borderRadius: BorderRadius.circular(16),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        ExcludeSemantics(
          child: Icon(
            icon ?? accent.icon,
            size: 18,
            color: accent.ink(context),
          ),
        ),
        const SizedBox(width: 6),
        Flexible(
          child: Text(
            label,
            style: Theme.of(context).textTheme.labelMedium?.copyWith(
              fontSize: 13,
              height: 1.3,
              color: accent.ink(context),
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
      ],
    ),
  );
}
