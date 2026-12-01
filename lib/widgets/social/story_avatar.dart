import 'package:flutter/material.dart';

import '../../theme/design_tokens.dart';
import '../../models/models.dart';
import 'post_gallery.dart';

/// Horizontal editorial tickets: no circular story ring.
class StoryAvatar extends StatelessWidget {
  const StoryAvatar({
    super.key,
    required this.label,
    required this.onTap,
    this.image,
    this.photo,
    this.size = 68,
    this.add = false,
    this.ring = true,
  });
  final String label;
  final VoidCallback onTap;
  final ImageProvider? image;
  final PostPhoto? photo;
  final double size;
  final bool add, ring;
  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: add ? 'Criar seu recorte' : 'Ver recorte de $label',
    child: Padding(
      padding: const EdgeInsets.only(right: 12, bottom: 4),
      child: SizedBox(
        width: 170,
        child: Material(
          color: (add ? ConexiaAccent.rose : ConexiaAccent.lilac).surface(
            context,
          ),
          borderRadius: BorderRadius.circular(28),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap,
            child: Stack(
              fit: StackFit.expand,
              children: [
                if (photo != null)
                  PostPhotoView(photo: photo!)
                else if (image != null)
                  Image(image: image!, fit: BoxFit.cover),
                if (photo != null || image != null)
                  const DecoratedBox(
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        begin: Alignment.topCenter,
                        end: Alignment.bottomCenter,
                        colors: [Color(0x33132123), Color(0xED132123)],
                      ),
                    ),
                  ),
                Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(
                        add ? '+ Criar recorte' : 'Recorte · 24h',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: photo != null || image != null
                              ? ConexiaColors.sun
                              : (add ? ConexiaAccent.rose : ConexiaAccent.lilac)
                                    .ink(context),
                          fontSize: 13,
                          fontWeight: FontWeight.w900,
                        ),
                      ),
                      Text(
                        label,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: photo != null || image != null
                              ? Colors.white
                              : ConexiaPalette.of(context).text,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}
