package service

import (
 "bytes"
 "testing"
)

func testPage(packets ...[]byte) []byte {
 h:=make([]byte,27);copy(h,[]byte("OggS"));h[26]=byte(len(packets))
 for _,p:=range packets{h=append(h,byte(len(p)))}
 for _,p:=range packets{h=append(h,p...)}
 return h
}
func TestPromptOpusPackets(t *testing.T){
 head:=make([]byte,19);copy(head,[]byte("OpusHead"))
 tags:=[]byte("OpusTags")
 // CELT fullband 20ms, one frame.
 frame:=[]byte{0xf8,0xff,0xfe}
 data:=testPage(head,tags,frame,frame)
 packets,err:=opusPackets(bytes.NewReader(data))
 if err!=nil||len(packets)!=2||!bytes.Equal(packets[0],frame){t.Fatalf("unexpected parse: %v",err)}
 if _,err=opusPackets(bytes.NewReader(data[:len(data)-1]));err==nil{t.Fatal("truncated packet accepted")}
 if _,err=opusPackets(bytes.NewReader(testPage(head,tags,[]byte{0xf9,0})));err==nil{t.Fatal("unsupported frame accepted")}
}
func TestPromptOutputBound(t *testing.T){
 b:=&cappedBuffer{limit:3}
 if _,err:=b.Write([]byte{1,2,3});err!=nil{t.Fatal(err)}
 if _,err:=b.Write([]byte{4});err==nil{t.Fatal("limit ignored")}
}
