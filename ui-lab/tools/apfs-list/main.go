// Read-only APFS directory inventory; no filesystem writes.
package main
import("fmt";"os";"strings";"github.com/deploymenttheory/go-apfs-v2/pkg/apfs")
func main(){f,e:=os.Open(os.Args[1]);if e!=nil{panic(e)};defer f.Close();c,e:=apfs.Open(f,&apfs.OpenOptions{Offset:24576});if e!=nil{panic(e)};sel:=os.Getenv("APFS_VOLUME");if sel==""{sel="role:system"};v,e:=c.VolumeBySelector(sel);if e!=nil{panic(e)};r,e:=v.RootDirectory();if e!=nil{panic(e)};for _,p:=range os.Args[2:]{d:=r;for _,s:=range strings.Split(strings.Trim(p,"/"),"/"){if s!=""{d,e=d.SubFileEntryByName(s);if e!=nil{panic(e)}}};n,e:=d.NumberOfSubFileEntries();if e!=nil{panic(e)};for i:=0;i<n;i++{x,e:=d.SubFileEntryByIndex(i);if e!=nil{panic(e)};name,_:=x.UTF8Name();size,_:=x.Size();fmt.Printf("%d\t%s/%s\n",size,p,name)}}}
