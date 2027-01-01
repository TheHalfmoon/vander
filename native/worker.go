package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

func main() {
	fmt.Println("ready")
	scanner := bufio.NewScanner(os.Stdin)
	for scanner.Scan() {
		line := scanner.Text()
		if len(line) > 129 {
			panic("oversize")
		}
		kind := line[0]
		var groups [16][]int
		var order []int
		var latest [4]int
		limits := [8]int{207, 206, 205, 204, 203, 202, 201, 200}
		var out []string
		var frames strings.Builder
		for i, c := range line[1:] {
			x := int(c - 'a')
			if x < 0 || x >= 16 {
				panic("invalid input")
			}
			switch kind {
			case 's':
				if len(groups[x]) == 0 {
					order = append(order, x)
				}
				groups[x] = append(groups[x], i)
			case 'm':
				out = append(out, strconv.Itoa(x*25600000+(x+1)*32768000))
			case 'b':
				ok := true
				for _, r := range limits {
					if x > r {
						ok = false
						break
					}
				}
				if ok {
					for j := range limits {
						limits[j] -= x
					}
					out = append(out, "1")
				} else {
					out = append(out, "0")
				}
			case 'l':
				out = append(out, []string{"pending", "failed", "succeeded"}[x%3])
			case 'u':
				latest[x%4] = max(latest[x%4], x/4)
				out = append(out, strconv.Itoa(latest[x%4]))
			case 'q':
				out = append(out, strconv.Itoa(x+1))
			case 'j':
				fmt.Fprintf(&frames, "data: {\"seq\": %d}\n\n", x)
			case 'h':
				state := "QUARANTINE"
				if x%2 == 1 && x%3 == 0 {
					state = "RETIRED"
				} else if x%2 == 0 && x%3 == 1 {
					state = "ADOPT"
				}
				out = append(out, state)
			default:
				panic("unknown kernel")
			}
		}
		if kind == 's' {
			for n := 0; len(out) < len(line)-1; n++ {
				for _, t := range order {
					if n < len(groups[t]) {
						out = append(out, strconv.Itoa(groups[t][n]))
					}
				}
			}
		}
		fmt.Println(frames.String() + strings.Join(out, " "))
	}
	if scanner.Err() != nil {
		panic(scanner.Err())
	}
}
