package media

import "testing"

func TestDTMF(t *testing.T) {
	var d Decoder
	if _, ok := d.Decode(1, 10, []byte{1, 0, 0, 1}); ok { t.Fatal("emitted before end") }
	if digit, ok := d.Decode(1, 10, []byte{1, 128, 0, 1}); !ok || digit != '1' { t.Fatal("missing digit") }
	if _, ok := d.Decode(1, 10, []byte{1, 128, 0, 1}); ok { t.Fatal("duplicate end") }
	if digit, ok := d.Decode(1, 20, []byte{1, 128, 0, 1}); !ok || digit != '1' { t.Fatal("repeated press lost") }
	if _, ok := d.Decode(1, 30, []byte{12, 128, 0, 1}); ok { t.Fatal("unsupported event") }
}
