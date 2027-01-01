package main

import (
	"encoding/binary"
	"io"
	"os"
)

func main() {
	var b [16]byte
	for {
		_, err := io.ReadFull(os.Stdin, b[:])
		if err == io.EOF {
			return
		}
		cpu := binary.LittleEndian.Uint64(b[:8])
		ram := binary.LittleEndian.Uint64(b[8:])
		if err != nil || cpu > 10000000000 || ram > 100000000000000 {
			os.Exit(1)
		}
		binary.LittleEndian.PutUint64(b[:8], cpu*25600000+ram*8000)
		if _, err := os.Stdout.Write(b[:8]); err != nil {
			os.Exit(2)
		}
	}
}
