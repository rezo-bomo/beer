// Minimal declarations for the guest's existing launchd compatibility API.
// Public contract: Apple's Apache-2.0 liblaunch/launch.h, not an implementation.
typedef void *BeerLaunchData;
extern BeerLaunchData launch_data_alloc(int),launch_data_new_string(const char*);
extern BeerLaunchData launch_msg(BeerLaunchData),launch_data_dict_lookup(BeerLaunchData,const char*);
extern _Bool launch_data_dict_insert(BeerLaunchData,BeerLaunchData,const char*);
extern int launch_data_get_type(BeerLaunchData),launch_data_get_errno(BeerLaunchData);
extern long long launch_data_get_integer(BeerLaunchData);
extern const char *launch_data_get_string(BeerLaunchData);
extern void launch_data_free(BeerLaunchData);
extern int *__error(void);
static BeerLaunchData beer_launch_request(const char *operation,const char *label){
 BeerLaunchData request=launch_data_alloc(1);
 launch_data_dict_insert(request,launch_data_new_string(label),operation);
 BeerLaunchData reply=launch_msg(request);launch_data_free(request);return reply;
}
static void beer_job_diagnostic(const char *label,int start_if_stopped){
 BeerLaunchData reply=beer_launch_request("GetJob",label);char line[1024];
 int type=reply?launch_data_get_type(reply):0;
 int n=snprintf(line,sizeof(line),"BEER_JOB label=%s reply_type=%d error=%d\n",label,type,reply?(type==9?launch_data_get_errno(reply):0):*__error());write(output,line,(size_t)n);
 if(type!=1){if(reply)launch_data_free(reply);return;}
 const char *keys[]={"Label","PID","LastExitStatus","Program","UserName","StandardOutPath","StandardErrorPath",0};long long pid=0;
 for(int i=0;keys[i];i++){
  BeerLaunchData value=launch_data_dict_lookup(reply,keys[i]);if(!value)continue;
  int kind=launch_data_get_type(value);
  if(kind==4){long long x=launch_data_get_integer(value);if(i==1)pid=x;n=snprintf(line,sizeof(line),"BEER_JOB_FIELD label=%s %s=%lld\n",label,keys[i],x);write(output,line,(size_t)n);}
  else if(kind==7){n=snprintf(line,sizeof(line),"BEER_JOB_FIELD label=%s %s=%s\n",label,keys[i],launch_data_get_string(value));write(output,line,(size_t)n);}
 }
 launch_data_free(reply);
 if(start_if_stopped&&!pid){
  reply=beer_launch_request("StartJob",label);type=reply?launch_data_get_type(reply):0;
  n=snprintf(line,sizeof(line),"BEER_JOB_START label=%s reply_type=%d error=%d\n",label,type,reply?(type==9?launch_data_get_errno(reply):0):*__error());write(output,line,(size_t)n);
  if(reply)launch_data_free(reply);
 }
}
