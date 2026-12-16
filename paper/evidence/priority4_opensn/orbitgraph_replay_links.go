package main

import (
	"NodeDaemon/data"
	"NodeDaemon/model"
	"NodeDaemon/pkg/link"
	"NodeDaemon/share/key"
	"encoding/json"
	"log"
	"os"
)

type spec struct {
	Name string
	PidA int
	PidB int
	DelayUS int64
	Loss int64
}

func main() {
	key.NodeIndex = 1
	var specs []spec
	if err := json.NewDecoder(os.Stdin).Decode(&specs); err != nil { log.Fatal(err) }
	for _, s := range specs {
		v := link.CreateVethLinkObject(model.LinkBase{
			LinkID: s.Name,
			EndInfos: [2]model.EndInfoType{
				{InstanceID: "a", EndNodeIndex: 1}, {InstanceID: "b", EndNodeIndex: 1},
			},
			Parameter: map[string]int64{"delay": s.DelayUS, "loss": s.Loss},
		})
		var err error
		if os.Args[1] == "down" {
			err = v.Disconnect()
		} else {
			data.SetInstancePid("a", s.PidA)
			data.SetInstancePid("b", s.PidB)
			err = v.Create()
			if err == nil { err = v.Enable() }
		}
		if err != nil { log.Fatal(err) }
	}
}
