import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../api.dart';
import '../state.dart';

/// Renders the stable answer contract: markdown text, then any structured tables as cards
/// (a phone has no room for a seven-column table), then the CRN copy action.
class AnswerView extends StatelessWidget {
  const AnswerView({super.key, required this.text, this.answer});
  final String text;
  final Answer? answer;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final app = AppScope.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        MarkdownBody(
          data: text,
          styleSheet: MarkdownStyleSheet.fromTheme(theme).copyWith(
            p: theme.textTheme.bodyMedium?.copyWith(height: 1.5),
            h2: theme.textTheme.titleMedium?.copyWith(
              color: theme.colorScheme.primary,
            ),
            h2Padding: const EdgeInsets.only(top: 10),
            tableBorder: TableBorder.all(color: theme.colorScheme.outline),
            tableCellsPadding: const EdgeInsets.symmetric(
              horizontal: 8,
              vertical: 6,
            ),
            tableColumnWidth: const IntrinsicColumnWidth(),
          ),
        ),
        for (final table in answer?.tables ?? const <AnswerTable>[]) ...[
          const SizedBox(height: 14),
          Text(
            table.title,
            style: theme.textTheme.titleSmall?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 8),
          for (final row in table.rows) TableRowCard(table: table, row: row),
        ],
        if (answer != null && answer!.crns.isNotEmpty) ...[
          const SizedBox(height: 6),
          OutlinedButton.icon(
            icon: const Icon(Icons.copy_rounded, size: 18),
            label: Text(app.t('copyCrns')),
            onPressed: () async {
              await Clipboard.setData(
                ClipboardData(text: answer!.crns.join(' ')),
              );
              if (context.mounted) {
                ScaffoldMessenger.of(context)
                    .showSnackBar(SnackBar(content: Text(app.t('copied'))));
              }
            },
          ),
        ],
      ],
    );
  }
}

/// One table row as a card: first column is the headline, the rest are label/value lines.
class TableRowCard extends StatelessWidget {
  const TableRowCard({super.key, required this.table, required this.row});
  final AnswerTable table;
  final Map<String, dynamic> row;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final columns = table.columns
        .where((column) => '${row[column.key] ?? ''}'.trim().isNotEmpty)
        .toList();
    if (columns.isEmpty) return const SizedBox.shrink();
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: theme.scaffoldBackgroundColor,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: theme.colorScheme.outline),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '${row[columns.first.key]}',
            style: theme.textTheme.titleSmall?.copyWith(
              fontWeight: FontWeight.w700,
            ),
          ),
          for (final column in columns.skip(1))
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text.rich(
                TextSpan(
                  children: [
                    TextSpan(
                      text: '${column.label}  ',
                      style: TextStyle(
                        color: theme.colorScheme.onSurfaceVariant,
                      ),
                    ),
                    TextSpan(text: '${row[column.key]}'),
                  ],
                ),
                style: theme.textTheme.bodySmall?.copyWith(height: 1.35),
              ),
            ),
        ],
      ),
    );
  }
}
