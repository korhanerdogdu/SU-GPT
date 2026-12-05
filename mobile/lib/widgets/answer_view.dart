import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../api.dart';
import '../design/icons.dart';
import '../design/motion.dart';
import '../design/theme.dart';
import '../design/tokens.dart';
import '../state.dart';
import 'ui.dart';

MarkdownStyleSheet answerStyleSheet(BuildContext context) {
  final theme = Theme.of(context);
  final c = context.colors;
  final body = AdvisuType.body.copyWith(color: c.foreground);
  return MarkdownStyleSheet.fromTheme(theme).copyWith(
    p: body,
    listBullet: body,
    strong: const TextStyle(fontWeight: FontWeight.w700),
    a: TextStyle(color: c.primaryEmphasis, decoration: TextDecoration.underline),
    h1: AdvisuType.titleLg.copyWith(color: c.foreground),
    h2: AdvisuType.title.copyWith(color: c.foreground),
    h3: AdvisuType.body.copyWith(color: c.foreground, fontWeight: FontWeight.w700),
    h1Padding: const EdgeInsets.only(top: AdvisuSpace.s2),
    h2Padding: const EdgeInsets.only(top: AdvisuSpace.s3),
    h3Padding: const EdgeInsets.only(top: AdvisuSpace.s2),
    blockSpacing: AdvisuSpace.s3,
    listIndent: AdvisuSpace.s6,
    code: AdvisuType.data.copyWith(color: c.foreground, backgroundColor: c.surfaceSunken),
    codeblockDecoration: BoxDecoration(color: c.surfaceSunken, borderRadius: BorderRadius.circular(AdvisuRadius.sm)),
    codeblockPadding: const EdgeInsets.all(AdvisuSpace.s3),
    blockquoteDecoration: BoxDecoration(
      color: c.primarySubtle,
      border: Border(left: BorderSide(color: c.primaryEmphasis, width: 3)),
    ),
    blockquotePadding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s3, vertical: AdvisuSpace.s2),
    horizontalRuleDecoration: BoxDecoration(border: Border(top: BorderSide(color: c.border))),
    tableHead: AdvisuType.bodySm.copyWith(color: c.foreground, fontWeight: FontWeight.w700),
    tableBody: AdvisuType.bodySm.copyWith(color: c.foreground),
    tableBorder: TableBorder.all(color: c.border),
    tableCellsPadding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s2, vertical: AdvisuSpace.s1 + 2),
    tableColumnWidth: const IntrinsicColumnWidth(),
  );
}

/// Renders the stable answer contract: markdown text, then structured tables as cards (a phone
/// has no room for a seven-column table), the CRN copy action and the source list.
class AnswerView extends StatelessWidget {
  const AnswerView({super.key, required this.text, this.answer, this.streaming = false});
  final String text;
  final Answer? answer;

  /// While streaming only the text is shown; structure and sources appear once it is complete.
  final bool streaming;

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final answer = this.answer;
    final schedule = answer?.kind == 'course_schedule';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        MarkdownBody(data: text, styleSheet: answerStyleSheet(context), softLineBreak: true),
        if (!streaming && answer != null) ...[
          for (final table in answer.tables) ...[
            const SizedBox(height: AdvisuSpace.s5),
            if (table.title.isNotEmpty) ...[
              Eyebrow(table.title),
              const SizedBox(height: AdvisuSpace.s2),
            ],
            for (var i = 0; i < table.rows.length; i++)
              TableRowCard(
                table: table,
                row: table.rows[i],
                stripe: schedule ? AdvisuCategorical.values[i % AdvisuCategorical.values.length] : null,
              ),
          ],
          if (answer.crns.isNotEmpty) ...[
            const SizedBox(height: AdvisuSpace.s2),
            OutlinedButton.icon(
              icon: const AdvisuIcon(AdvisuIcons.copy, size: 18),
              label: Text(app.t('copyCrns')),
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: answer.crns.join(' ')));
                if (context.mounted) {
                  ScaffoldMessenger.of(context)
                    ..hideCurrentSnackBar()
                    ..showSnackBar(SnackBar(content: Text(app.t('copied'))));
                }
              },
            ),
          ],
          if (answer.sources.isNotEmpty) ...[
            const SizedBox(height: AdvisuSpace.s4),
            SourceList(sources: answer.sources),
          ],
        ],
      ],
    );
  }
}

/// One table row as a card: first column is the headline, the rest are label/value lines.
/// Schedule rows carry a categorical stripe so a course keeps its colour across the answer.
class TableRowCard extends StatelessWidget {
  const TableRowCard({super.key, required this.table, required this.row, this.stripe});
  final AnswerTable table;
  final Map<String, dynamic> row;
  final Color? stripe;

  @override
  Widget build(BuildContext context) {
    final c = context.colors;
    final columns = table.columns.where((column) => '${row[column.key] ?? ''}'.trim().isNotEmpty).toList();
    if (columns.isEmpty) return const SizedBox.shrink();
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: AdvisuSpace.s2),
      decoration: BoxDecoration(
        color: c.background,
        borderRadius: BorderRadius.circular(AdvisuRadius.control),
        border: Border.all(color: c.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (stripe != null) Container(width: 4, color: stripe),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.all(AdvisuSpace.s3),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${row[columns.first.key]}',
                      style: AdvisuType.body.copyWith(color: c.foreground, fontWeight: FontWeight.w700),
                    ),
                    for (final column in columns.skip(1))
                      Padding(
                        padding: const EdgeInsets.only(top: AdvisuSpace.s1),
                        child: Text.rich(
                          TextSpan(
                            children: [
                              TextSpan(text: '${column.label}  ', style: TextStyle(color: c.foregroundMuted)),
                              TextSpan(text: '${row[column.key]}'),
                            ],
                          ),
                          style: AdvisuType.bodySm.copyWith(color: c.foreground),
                        ),
                      ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Collapsible list of the sources the server attached. Labels are shown verbatim in the mono
/// face so they read as references, not prose.
class SourceList extends StatefulWidget {
  const SourceList({super.key, required this.sources});
  final List<String> sources;

  @override
  State<SourceList> createState() => _SourceListState();
}

class _SourceListState extends State<SourceList> {
  bool _open = false;

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final c = context.colors;
    final motion = Motion.of(context);
    return Container(
      decoration: BoxDecoration(border: Border(top: BorderSide(color: c.border))),
      padding: const EdgeInsets.only(top: AdvisuSpace.s1),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Semantics(
            button: true,
            expanded: _open,
            child: InkWell(
              key: const Key('sources-toggle'),
              borderRadius: BorderRadius.circular(AdvisuRadius.sm),
              onTap: () => setState(() => _open = !_open),
              child: ConstrainedBox(
                constraints: const BoxConstraints(minHeight: minTapTarget),
                child: Row(
                  children: [
                    AdvisuIcon(AdvisuIcons.file, size: AdvisuIconMetrics.sizeSm, color: c.foregroundMuted),
                    const SizedBox(width: AdvisuSpace.s2),
                    Expanded(child: Eyebrow(app.t('sources', {'count': widget.sources.length}))),
                    AnimatedRotation(
                      turns: _open ? 0.5 : 0,
                      duration: motion.base,
                      curve: AdvisuMotion.standard,
                      child: AdvisuIcon(AdvisuIcons.chevronDown, size: AdvisuIconMetrics.sizeMd, color: c.foregroundMuted),
                    ),
                  ],
                ),
              ),
            ),
          ),
          AnimatedSize(
            duration: motion.base,
            curve: AdvisuMotion.standard,
            alignment: Alignment.topLeft,
            child: !_open
                ? const SizedBox(width: double.infinity)
                : Padding(
                    padding: const EdgeInsets.only(bottom: AdvisuSpace.s1),
                    child: Wrap(
                      spacing: AdvisuSpace.s1 + 2,
                      runSpacing: AdvisuSpace.s1 + 2,
                      children: [
                        for (final source in widget.sources)
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: AdvisuSpace.s2, vertical: AdvisuSpace.s1),
                            decoration: BoxDecoration(
                              color: c.surfaceSunken,
                              border: Border.all(color: c.border),
                              borderRadius: BorderRadius.circular(AdvisuRadius.xs),
                            ),
                            child: Text(source, style: AdvisuType.data.copyWith(color: c.foregroundMuted)),
                          ),
                      ],
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}
