"""Generate a single CloudFormation upload from the current Lambda source."""
import base64
import json
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# The same inline code is used by three Lambdas. Compress it to keep the
# CloudFormation template below the 51,200-byte direct-upload limit.
packed = base64.b85encode(zlib.compress((ROOT / "backend.py").read_bytes(), 9)).decode("ascii")
SOURCE = ("import base64,zlib\nexec(zlib.decompress(base64.b85decode(" + repr(packed)
          + ")).decode(),globals())\n")
resources = {}
outputs = {}


def ref(name):
    return {"Ref": name}


def attr(name, key="Arn"):
    return {"Fn::GetAtt": [name, key]}


def sub(value):
    return {"Fn::Sub": value}


def add(name, kind, **properties):
    resources[name] = {"Type": "AWS::" + kind, "Properties": properties}
    return ref(name)


def allow(actions, targets):
    return dict(Effect="Allow", Action=actions, Resource=targets)


def document(*statements):
    return dict(Version="2012-10-17", Statement=list(statements))


def permission(name, fn, service, source):
    add(name, "Lambda::Permission", FunctionName=ref(fn), Action="lambda:InvokeFunction",
        Principal=service + ".amazonaws.com", SourceArn=source, SourceAccount=ref("AWS::AccountId"))


ARN = "arn:${AWS::Partition}:iot:${AWS::Region}:${AWS::AccountId}:"
COMMAND = "smartwaste/car/car01/command"
BIN_COMMANDS = [f"smartwaste/bins/{device}/command" for device in ("bin01", "bin02")]
for name, field in [("Devices", "device_id"), ("Tasks", "task_id"),
                    ("Requests", "bin_id")]:
    add(name, "DynamoDB::Table", BillingMode="PAY_PER_REQUEST",
        KeySchema=[dict(AttributeName=field, KeyType="HASH")],
        AttributeDefinitions=[dict(AttributeName=field, AttributeType="S")])
    resources[name].update(DeletionPolicy="Retain", UpdateReplacePolicy="Retain")
    outputs[name + "Table"] = ref(name)

pool = add("Pool", "Cognito::UserPool", AdminCreateUserConfig={"AllowAdminCreateUserOnly": True})
client = add("Client", "Cognito::UserPoolClient", UserPoolId=pool, GenerateSecret=False,
             ExplicitAuthFlows=["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"],
             PreventUserExistenceErrors="ENABLED")
outputs.update(UserPoolId=pool, ClientId=client)
api = add("Api", "ApiGatewayV2::Api", ProtocolType="HTTP", Name=ref("AWS::StackName"),
          CorsConfiguration=dict(AllowOrigins=["http://localhost:5050", "http://127.0.0.1:5050"],
                                 AllowMethods=["GET", "POST", "DELETE"],
                                 AllowHeaders=["authorization", "content-type", "idempotency-key"]))
outputs["ApiUrl"] = attr("Api", "ApiEndpoint")
auth = add("Auth", "ApiGatewayV2::Authorizer", ApiId=api, AuthorizerType="JWT",
           Name="Cognito", IdentitySource=["$request.header.Authorization"],
           JwtConfiguration=dict(Audience=[client], Issuer=attr("Pool", "ProviderURL")))

for name, handler in [("Rest", "api"), ("Ingest", "iot"), ("Check", "timeout")]:
    statements = [allow(["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:ConditionCheckItem"],
                        [attr("Devices"), attr("Tasks"), attr("Requests")]),
                  allow("dynamodb:Scan", attr("Requests"))]
    env = dict(DEVICE_TABLE=ref("Devices"), TASK_TABLE=ref("Tasks"),
               REQUEST_TABLE=ref("Requests"), MANUAL_PRIORITY=ref("ManualPriority"),
               PRIORITY_DOUBLING=ref("PriorityDoubling"))
    statements.append(allow("iot:Publish", sub(ARN + "topic/" + COMMAND)))
    if name == "Ingest":
        statements.append(allow("iot:Publish", [sub(ARN + "topic/" + topic)
                                                 for topic in BIN_COMMANDS]))
    env["IOT_ENDPOINT"] = sub("https://${IotHost}")
    add(name + "Role", "IAM::Role", AssumeRolePolicyDocument=document(dict(
        Effect="Allow", Principal={"Service": "lambda.amazonaws.com"}, Action="sts:AssumeRole")),
        ManagedPolicyArns=[sub("arn:${AWS::Partition}:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")],
        Policies=[dict(PolicyName="Data", PolicyDocument=document(*statements))])
    add(name, "Lambda::Function", Runtime="python3.12", Role=attr(name + "Role"),
        Code={"ZipFile": SOURCE}, Handler=f"index.{handler}_handler",
        Timeout=15, Environment={"Variables": env})
    add(name + "Logs", "Logs::LogGroup", LogGroupName=sub("/aws/lambda/${" + name + "}"),
        RetentionInDays=7)

add("Integration", "ApiGatewayV2::Integration", ApiId=api, IntegrationType="AWS_PROXY",
    IntegrationUri=attr("Rest"), PayloadFormatVersion="2.0")
for name, route in [("Bins", "GET /bins"), ("Vehicle", "GET /vehicle"),
                    ("RequestsList", "GET /requests"),
                    ("RequestDelete", "DELETE /requests/{bin_id}"),
                    ("Task", "GET /tasks/{task_id}"), ("Collect", "POST /collect")]:
    add(name, "ApiGatewayV2::Route", ApiId=api, RouteKey=route, AuthorizationType="JWT",
        AuthorizerId=auth, Target=sub("integrations/${Integration}"))
add("Stage", "ApiGatewayV2::Stage", ApiId=api, StageName="$default", AutoDeploy=True)
permission("ApiInvoke", "Rest", "apigateway",
           sub("arn:${AWS::Partition}:execute-api:${AWS::Region}:${AWS::AccountId}:${Api}/*/*/*"))

for name, topic in [("BinRule", "bins/+/status"), ("CarRule", "car/car01/status"),
                    ("TaskRule", "tasks/events"),
                    ("UnloadRule", "car/car01/unload/status")]:
    add(name, "IoT::TopicRule", TopicRulePayload=dict(
        Sql=f"SELECT *, topic() AS topic FROM 'smartwaste/{topic}'",
        AwsIotSqlVersion="2016-03-23", RuleDisabled=False,
        Actions=[{"Lambda": {"FunctionArn": attr("Ingest")}}]))
    permission(name + "Invoke", "Ingest", "iot", attr(name))

add("Timer", "Events::Rule", ScheduleExpression="rate(1 minute)", State="ENABLED",
    Targets=[dict(Id="CheckTasks", Arn=attr("Check"))])
permission("TimerInvoke", "Check", "events", attr("Timer"))

for device in ("bin01", "bin02", "car01"):
    car = device == "car01"
    statements = [allow("iot:Connect", sub(ARN + "client/" + device))]
    topics = ["car/car01/status", "tasks/events"] if car else [f"bins/{device}/status"]
    statements.append(allow("iot:Publish", [sub(ARN + "topic/smartwaste/" + t) for t in topics]))
    if car:
        statements.extend([allow("iot:Subscribe", sub(ARN + "topicfilter/" + COMMAND)),
                           allow("iot:Receive", sub(ARN + "topic/" + COMMAND))])
    else:
        command = f"smartwaste/bins/{device}/command"
        statements.extend([allow("iot:Subscribe", sub(ARN + "topicfilter/" + command)),
                           allow("iot:Receive", sub(ARN + "topic/" + command))])
    outputs[device + "Policy"] = add(device + "Policy", "IoT::Policy",
                                    PolicyDocument=document(*statements))

outputs["car01DumperPolicy"] = add("car01DumperPolicy", "IoT::Policy",
    PolicyDocument=document(
        allow("iot:Connect", sub(ARN + "client/car01-dumper")),
        allow("iot:Subscribe", sub(ARN + "topicfilter/" + COMMAND)),
        allow("iot:Receive", sub(ARN + "topic/" + COMMAND)),
        allow("iot:Publish", sub(ARN + "topic/smartwaste/car/car01/unload/status"))))

template = dict(AWSTemplateFormatVersion="2010-09-09", Description="Smart waste collection dispatch",
                Parameters=dict(IotHost=dict(Type="String", Description="IoT Data-ATS hostname only",
                    AllowedPattern=r"[a-z0-9-]+-ats\.iot\.[a-z0-9-]+\.amazonaws\.com"),
                    ManualPriority=dict(Type="Number", Default=150, MinValue=0,
                                        Description="Priority of user collection requests"),
                    PriorityDoubling=dict(Type="Number", Default=5, MinValue=1,
                                          Description="Fill percent points that double automatic priority")),
                Resources=resources, Outputs={k: {"Value": v} for k, v in outputs.items()})

if __name__ == "__main__":
    path = ROOT / "stack.json"
    payload = json.dumps(template, separators=(",", ":")).encode()
    if len(payload) > 51200:
        raise ValueError("Template exceeds direct request size")
    path.write_bytes(payload)
    print(path, len(payload), "bytes")
