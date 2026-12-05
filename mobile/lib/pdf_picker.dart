import 'package:file_picker/file_picker.dart';

/// A file the student chose on the device: its name and its bytes.
typedef PickedFile = ({String name, List<int> bytes});

/// Opens the system document picker; resolves to null when the student cancels. Injected into
/// [AppState] so widget tests can stand in for the platform picker.
typedef PdfPicker = Future<PickedFile?> Function();

/// The platform picker (`file_picker`), limited to PDF documents.
Future<PickedFile?> pickPdfFromDevice() async {
  final file = await FilePicker.pickFile(type: FileType.custom, allowedExtensions: const ['pdf']);
  if (file == null) return null;
  return (name: file.name, bytes: await file.readAsBytes());
}
