import 'package:flutter/material.dart';

import 'upload_queue.dart';

/// Shown at the top of the app while call recordings are still on the phone, so nobody wonders where a recording went.
class UploadBanner extends StatelessWidget {
  const UploadBanner({super.key});

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<UploadStatus>(
        valueListenable: UploadQueue.status,
        builder: (context, s, _) {
          if (s.waiting == 0) return const SizedBox.shrink();
          final scheme = Theme.of(context).colorScheme;
          final n = '${s.waiting} call recording${s.waiting == 1 ? '' : 's'}';
          final problem = s.lastError.isNotEmpty && !s.busy;
          return Material(
            color: problem ? scheme.errorContainer : scheme.primaryContainer,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 10, 8, 10),
              child: Row(children: [
                s.busy
                    ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                    : Icon(problem ? Icons.cloud_off_outlined : Icons.cloud_upload_outlined),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(s.busy ? 'Uploading $n…' : '$n saved on this phone, waiting to upload', style: const TextStyle(fontWeight: FontWeight.w600)),
                    if (problem)
                      Text('${s.lastError} The app keeps trying by itself.', maxLines: 3, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.bodySmall),
                  ]),
                ),
                TextButton(onPressed: s.busy ? null : () => UploadQueue.flush(force: true), child: const Text('Retry now')),
              ]),
            ),
          );
        },
      );
}
