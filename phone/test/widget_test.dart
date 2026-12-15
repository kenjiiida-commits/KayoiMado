import 'package:flutter_test/flutter_test.dart';
import 'package:kayoimado_phone/main.dart';

void main() {
  test('スマホでの保存先', () {
    expect(phonePath('勉強資料'), '/storage/emulated/0/勉強資料');
    expect(phonePath('a/b'), '/storage/emulated/0/a_b');
    expect(hintedType('kayoi-r-abcde-fghij'), 'receiveonly');
    expect(hintedType('abcde-fghij'), null);
    expect(hintedType(newFolderId('s')), 'sendonly');
  });
}
