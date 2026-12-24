# 16 - Project 2: Safe remediation with approval

> **TL;DR.** The first responder of [post 15](mcp-015) can only look at a Kubernetes cluster. Now this server for the Model Context Protocol (MCP) gets three tools that restart, scale and roll back, each after a person has said yes. But what exactly did the person say yes to, and is it what the tool then does? A rollback can go wrong in several ways without a single error, and report success each time.

![Four numbered stages run left to right. Propose: the model calls scale_deployment on checkout with 5 replicas, with no approval argument, because Resolve strips it from the schema. Guard: a resolver runs guard_namespace and guard_replicas before anything is shown. Approve: a preview built from the arguments alone goes out in an input_required result, and the client asks a person and retries with a new id and the answer. Apply and verify: the scale patch, a second read with requested and observed replicas side by side, and the same preview text returned. A red arrow from the guard stage marks that a request for 500 replicas, with a maximum of 20, ends with no question shown.](diagrams/01-propose-preview-approve.svg)

*The limits come before the question, and the change comes after the answer.*

<details>
<summary>In a hurry? The whole post in one minute</summary>

Reading the full post? Leave this closed, because it gives away the answers.

- **The approval is a parameter that the model cannot see.** The server answers the first call with a question, and changes nothing until a retry brings a yes. Whether a person gave that yes is up to the host.
- **The question holds still while the person reads.** So it contains no live reading, such as the current replica count, and it does not show what the cluster looks like at that moment.
- **"The revision before the current one" is a position.** When a colleague deployed during such a question, the approved rollback went back to the faulty version. Our question names the revision and its images.
- **A rollback restores the pod template, and little else.** Replica count, ConfigMaps and databases stay as they are. An image-only rollback does not even restore the template.
- **A label does not prove ownership.** Without a check of the owner, the rollback of `checkout` restored the image of its canary, and reported success.
- **Limits belong before the question.** And they only catch mistakes. The role of the service account decides what the server can reach.

**Have ten minutes?** Read [Section 3](#3-the-preview-and-why-it-must-be-a-pure-function) for the question, [Section 7](#7-the-replicaset-ownership-trap) for the two rollbacks that hit the wrong target, and [Section 8](#8-blast-radius-limits-checked-before-anyone-is-asked) for the limits.

</details>

> **Before you start.** Every result below comes from the fake cluster of the project's tests. No real cluster was used.
>
> **Prerequisites:** [Post 15 - Project 2: A DevOps first responder](mcp-015), [Post 08 - Elicitation and MRTR: asking the user mid-call](mcp-008).
>
> **Safe to skip?** You can skip this post if you can hide an approval from a tool's published schema, keep a rollback from restoring only images or another deployment's template, and place a limit where it refuses before anyone is asked.
>
> **After reading, you will be able to:**
>
> - Gate a mutating tool behind an approval the model can neither see nor forge.
> - Render a change preview that is provably identical in the question and in the result.
> - Roll a deployment back the way kubectl rollout undo does, and say what that does not cover.
> - Put blast-radius limits where they fire before a human is asked.

---

## 1. The question: how does a tool that changes a cluster prove a human saw the change first?

In the operating theatre everything is ready. Then, just before the first cut, the whole team stops. Somebody reads aloud: the patient's name, the operation, the side. The others listen, and each of them may say "wait".

It takes less than a minute, and it is a good question to copy. Nobody asks "Are we ready?", because everybody would say yes. What is read aloud is specific enough to be wrong, so that somebody can notice.

Our server needs such a moment. [Post 15](mcp-015) built the half that reads: eight tools that list, describe, read logs, and diagnose. This post adds the half that acts, and keeps it small:

| Tool | What it does | Reversible? |
|---|---|---|
| `restart_pod` | deletes a pod, so that its controller creates a replacement | no |
| `scale_deployment` | sets `spec.replicas`, the number of pods | partly |
| `rollback_deployment` | replaces `spec.template`, the description of the pods, with that of an earlier revision | yes, by rolling forward |

Many more tools would be useful. The test is another one: can you describe the change completely, in words that a person can judge in the ten seconds they will spend on it? "Delete this pod" passes. "Reconcile the cluster to the desired state" does not.

All three tools live in [`remediate.py`](codebox), the only module of the package with a `delete_` or `patch_` call. `get_rollout_history` is there too, because it shows what a rollback can go back to. If `__init__.py` did not import this module, the process would have none of the four, which is stronger than a switch.

**So what does a yes cover, and what can still go wrong after it?**

## 2. What "approval" cannot mean

[Post 08](mcp-008) showed why an `approved: bool` parameter protects nobody. [`approval_wire.py`](codebox) publishes one on a throwaway server and prints what the model is told:

```
restart_pod          properties=['pod_name', 'approved'] required=['pod_name', 'approved']
```

The model fills in its own permission. The annotation `destructive_hint=True`, which all three tools carry, does not help either. The specification's [Tools page](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) says that clients **must** treat annotations as untrusted unless they come from a trusted server. The [Schema page](https://modelcontextprotocol.io/specification/2026-07-28/schema) adds: "Clients should never make tool use decisions based on `ToolAnnotations` received from untrusted servers."

A host has a duty of its own here. The [overview](https://modelcontextprotocol.io/specification/2026-07-28) says that hosts must obtain the user's consent before they invoke any tool, and also that MCP cannot enforce this. Our server cannot see whether it happened. So it asks for itself.

### The approval on the wire

It uses the mechanism of post 08, a Multi Round-Trip Request (MRTR). The server answers the call with a result of type `input_required` that contains the question. The client asks the user, and sends the same call again with the answer. In the code of [`remediate.py`](codebox), the approval is a parameter that only the server fills in:

```python
@mcp.tool(title="Scale a deployment", annotations=SCALING)
async def scale_deployment(
    deployment_name: str,
    replicas: int,
    approval: Annotated[ElicitationResult[Approval], Resolve(confirm_scale)],
    namespace: str = "default",
) -> ScaleResult:
```

`Resolve` takes `approval` out of the published schema and fills it by calling `confirm_scale`, a function that returns the question. The model is told about the rest:

```
restart_pod          properties=['pod_name', 'namespace'] required=['pod_name']
                     readOnly=False destructive=True idempotent=False openWorld=False
scale_deployment     properties=['deployment_name', 'replicas', 'namespace'] required=['deployment_name', 'replicas']
                     readOnly=False destructive=True idempotent=True openWorld=False
rollback_deployment  properties=['deployment_name', 'namespace', 'revision'] required=['deployment_name']
                     readOnly=False destructive=True idempotent=False openWorld=False
```

The script also records the messages of one approved `scale_deployment` call, over the in-memory transport of the software development kit (SDK). Before the question, no call had reached the cluster: `kubernetes calls made before the human was asked: []`. After the answer there was one write, `patch_namespaced_deployment_scale`.

<details>
<summary>Show the question and the retry as JSON-RPC messages</summary>

The first call had `id` 2. The text of the question and the sealed `requestState` are shortened.

```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "inputRequests": {
      "k8s_responder.remediate:confirm_scale": {
        "method": "elicitation/create",
        "params": {
          "message": "<the question, printed by preview_answers.py>",
          "mode": "form",
          "requestedSchema": {
            "properties": {
              "approve": {
                "description": "Apply this change to the cluster.",
                "title": "Approve",
                "type": "boolean"
              },
              "reason": {
                "default": "",
                "description": "Optional note. If the change is made, the note goes into the server log and into the result that the model reads. A rollback also stores it on the deployment, as kubernetes.io/change-cause. Write nothing confidential in it.",
                "title": "Reason",
                "type": "string"
              }
            },
            "required": [
              "approve"
            ],
            "type": "object"
          }
        }
      }
    },
    "requestState": "v1.<sealed, shortened here>",
    "resultType": "input_required",
    "_meta": {
      "io.modelcontextprotocol/serverInfo": {
        "name": "k8s-responder",
        "version": ""
      }
    }
  }
}
```

The retry has a new `id`, the same arguments, and the same `requestState`. The answer sits in `params`, beside `name` and `arguments`:

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "inputResponses": {
      "k8s_responder.remediate:confirm_scale": {
        "action": "accept",
        "content": {
          "approve": true,
          "reason": "paged at 02:00"
        }
      }
    },
    "requestState": "v1.<sealed, shortened here>",
    "name": "scale_deployment",
    "arguments": {
      "deployment_name": "checkout",
      "replicas": 5
    },
    "_meta": "<the same three keys as leg 1>"
  }
}
```

The key `k8s_responder.remediate:confirm_scale` is the module and the name of the resolver, so every worker that runs the same code arrives at the same key.

</details>

A test in [`test_server.py`](codebox) compares the whole set of published arguments, for all three tools. A check for the name `approval` alone would stay green if a second hidden parameter leaked into the schema.

### Who can say yes

The approval keeps the model out. It does not prove that a person was there: the server learns that the client reported a yes, and no more (post 08). The `requestState` ties that yes to this tool and these arguments, for ten minutes by default. If the server runs as several workers, they need one shared key, or a retry that reaches another worker is refused. This project sets no key, so it is built for one process.

> **Watch out.** With its `--http` option, this server listens on your own machine by default, and it has no login. Any program there that reaches the port can call a tool and also send the yes. Over standard input and output (stdio), only the host that started the server can do that. Before you serve it to others, add the authorisation of [post 20](mcp-020).

And a host that cannot show a question? Its client does not declare the elicitation capability, and the [MRTR page](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr) forbids the server to ask it. The call fails before the tool runs:

```
MCPError -32021: Client did not declare the form elicitation capability required by resolver 'k8s_responder.remediate:confirm_scale'
data: {"requiredCapabilities": {"elicitation": {"form": {}}}}
kubernetes calls: []
```

That is the safe way to fail, but it is a protocol error (`MISSING_REQUIRED_CLIENT_CAPABILITY`), and to a user it looks like a broken tool. In a test, `Client(mcp)` without an `elicitation_callback` gives the same error.

## 3. The preview, and why it must be a pure function

"Are you sure?" gives a person nothing to check. A useful question names the operation, the target, the exact call to the application programming interface (API), whether it can be undone, and how far it reaches. In [`remediate.py`](codebox) that is a `ChangePreview`:

```python
@dataclass
class ChangePreview:
    """What a remediation will do, in the words the human is asked to approve.

    Built from the tool's arguments and, for a rollback, from the revision it will
    restore. Nothing in here follows the state of the pods, which is what keeps
    the rendered question the same across rounds of the approval exchange.
    """

    operation: str
    target: str
    namespace: str
    change: str
    api_call: str
    reversible: str
    blast_radius: str
```

Its method `as_question()` turns it into text. For `scale_deployment("checkout", 5)`, [`preview_answers.py`](codebox) prints:

```
Approve this change to the cluster?

  operation:    scale deployment
  target:       deployment/checkout
  namespace:    default
  change:       set spec.replicas to 5
  api call:     PATCH /apis/apps/v1/namespaces/default/deployments/checkout/scale
  reversible:   Partly. The replica count can be set back, but pods terminated on the way down do not come back, and pods created on the way up start cold.
  blast radius: Every pod of this deployment. Scaling to 5 changes how much traffic it can serve and how much cluster capacity it holds.
```

One thing is missing on purpose: how many replicas there are now. Every line comes from the tool's arguments. That makes the preview a **pure function**: the same arguments give the same text, whatever the cluster is doing. That is stricter than the SDK needs, and the simplest way to be safe. (For the rollback, see Section 7.)

The reason is a rule from post 08. The SDK runs the resolver again on every round, and recognises an answered question by a digest of its exact text. If the text has changed, the answer no longer counts, and the user is asked again. The script counts this on a throwaway server, for one question that holds still and one that contains a moving count. The user approves everything:

```
stable  resolver runs=2 questions shown=1 distinct=1 ended: 'scaled to 5'
live    resolver runs=11 questions shown=10 distinct=10 ended: InputRequiredRoundsExceededError: Server returned InputRequiredResult for more than 10 rounds; raise input_required_max_rounds on the Client, or use client.session.<method>(..., allow_input_required=True) to drive the loop manually.
```

Ten times yes, and nothing happened. So the project divides the work. The preview describes the **intended** change. What the cluster looked like before and after, the **observed** state, is read in the body of the tool and returned in the result.

`test_the_same_arguments_render_the_same_question` keeps it that way. It asks, changes the replica count behind the scenes, asks again, and compares the two texts.

> **Watch out.** The names in the question come from the model. A `pod_name` with a line break in it could add a line of its own to the text, such as a friendlier `reversible:`. So each resolver first checks the names against the [rules of Kubernetes](https://kubernetes.io/docs/concepts/overview/working-with-objects/names/), which allow no line break, no `/` and no `..`.

### The same text in the result

`ScaleResult`, `RestartResult` and `RollbackResult` each have a field `preview`. The tool calls the same function with the same values, so the text equals the one in the question.

> **Find the mistake.** A colleague writes in the incident report: "The result contains the exact preview that Sam approved, word for word. So we have proof that the change was made as approved." What does the preview not prove?

<details>
<summary>Show the mistake</summary>

**That anything was changed.** The preview is computed from the arguments and says what was *asked*. A refused call returns it too. What happened stands in other fields: `approved`, `applied`, and the observed values.

</details>

### Four answers

As in post 08, `accept` means only that the form came back. The box in it may be empty. The project keeps all four cases apart, in [`remediate.py`](codebox):

```python
def _refusal(approval: ElicitationResult[Approval], what: str) -> str | None:
    """Turn a non-approval into the sentence we will report, or None if approved."""
    if isinstance(approval, DeclinedElicitation):
        return f"Not applied. The user declined to approve {what}."
    if isinstance(approval, CancelledElicitation):
        return f"Not applied. The approval prompt for {what} was dismissed."
    if isinstance(approval, AcceptedElicitation) and not approval.data.approve:
        return f"Not applied. The user answered no to {what}."
    return None
```

Only the fourth answer writes to the cluster:

```
decline                    asked=1 isError=false approved=false applied=false writes=[]
                           outcome='Not applied. The user declined to approve scaling checkout to 6 replica(s).'
cancel                     asked=1 isError=false approved=false applied=false writes=[]
                           outcome='Not applied. The approval prompt for scaling checkout to 6 replica(s) was dismissed.'
accept {"approve": false}  asked=1 isError=false approved=false applied=false writes=[]
                           outcome='Not applied. The user answered no to scaling checkout to 6 replica(s).'
accept {"approve": true}   asked=1 isError=false approved=true applied=true writes=['patch_namespaced_deployment_scale']
                           outcome="Scaled 'checkout' up from 3 to 6 replica(s) in namespace 'default'. spec.replicas now reads 6. The pods themselves take time to follow; call list_pods to watch them converge."
```

The specification leaves open what a tool returns after a no. Ours returns a sentence without `isError`, because a user who says no is not a failure of the tool.

## 4. Restart, and what a restart actually is

Kubernetes has no restart verb for a pod. You delete it. If a controller owns it, for example a **ReplicaSet**, the object that keeps a set of equal pods running, the controller notices that one is missing and creates a replacement.

If no controller owns the pod, nothing recreates it. The person approved a restart, and this would be a removal. So the tool stops. [`restart_scale.py`](codebox) approves the restart of such a pod:

```json
{
  "approved": true,
  "applied": false,
  "outcome": "Refused. Pod 'orphan-pod' has no controlling owner, so deleting it would not restart it, it would remove it permanently. Delete it with kubectl if that is genuinely what you want.",
  "warnings": [
    "A pod with no controller is usually either created by hand or left behind by a deleted controller."
  ]
}
```

`approved: true, applied: false` are two separate facts, and the result keeps them apart.

### Look again after the delete

When Kubernetes accepts a delete, the pod is marked for deletion. It may still be there for a while. So the tool reads it back:

```python
    try:
        after = await call(
            conn.core_v1.read_namespaced_pod, name=pod_name, namespace=namespace
        )
        if after.metadata.uid != pod.metadata.uid:
            state = "It is gone, and a new pod already has its name."
        elif after.metadata.deletion_timestamp:
            state = "It is terminating."
        else:
            state = "It is still present with no deletion timestamp."
    except ClusterError as err:
        if err.status == 404:
            state = "It is gone."
        else:
            state = f"The state after it could not be read ({err})."
            warnings.append("Could not read the pod back to confirm the delete.")
```

The fake cluster removes a pod at once. The script changes it twice, to show a pod that is only marked and a second read that is forbidden:

```
  pod removed at once:     controller='ReplicaSet/checkout-3c' writes=['delete_namespaced_pod']
                           outcome="Deleted pod 'checkout-3c-aaa' in namespace 'default'. It is gone. ReplicaSet/checkout-3c is responsible for creating the replacement; call list_pods to see it appear."
  pod marked for deletion: It is terminating.
  read-back forbidden:     The state after it could not be read (Kubernetes API error 403 Forbidden). warnings=['Could not read the pod back to confirm the delete.']
```

In the last case the outcome begins with "Kubernetes accepted the deletion", and claims no more.

> **Watch out.** A StatefulSet, the controller for databases and the like, gives the new pod the *old* name. So the delete carries the `uid` of the pod that was read, and Kubernetes refuses it if another pod has the name by then. But the approved retry reads the pod afresh, so one approval can still hit twice: we sent the approved retry for the pod `db-0` two times, as may happen after a network fault, and [`moving_target.py`](codebox) shows two deleted pods. A seal does not stop a second use (post 08).

## 5. Scale, and reading back rather than assuming

`scale_deployment` patches `spec.replicas` through the deployment's `scale` subresource. The result has three numbers: `previous_replicas`, `requested_replicas`, and `observed_replicas`, which comes from a second read right after the patch.

> **Predict first.** A **HorizontalPodAutoscaler** looks after `checkout`. It is a part of Kubernetes that sets the number of replicas by load, and by default it looks every 15 seconds. It wants 3. You approve a scale to 6. What will the result of our tool most likely say?
>
> - **A.** `observed_replicas: 3`, with a warning about the autoscaler.
> - **B.** `observed_replicas: 6`, without a warning.
> - **C.** An error, because the autoscaler owns the number.

<details>
<summary>Check your prediction</summary>

**B.** The second read comes at once, and the autoscaler has probably not looked again yet. It may set the count back to 3 within seconds, or only after minutes: before it scales down, it looks at what it wanted during the last five minutes, and takes the highest number. The result was true when it was written.

</details>

So the second read catches what changes the number *immediately*, such as an admission webhook, a program that may alter a request on its way into the cluster. The script plays that case with a fake that keeps the old count:

```
to 6:  previous=3 requested=6 observed=6 warnings=[]
to 6, against a cluster that keeps the old count:
       previous=3 requested=6 observed=3
       warnings=['The deployment reads back as 3 replica(s), not 6. A HorizontalPodAutoscaler or an admission webhook may be overriding this setting.']
```

For the slower case, call `list_deployments` again after half a minute, and once more after five minutes.

And if the second read fails? The change was accepted, and nobody has seen it. The result says that, with -1 for a count that was not read:

```
to 6, and the second read is forbidden:
       applied=true observed=-1 outcome="Kubernetes accepted the change of 'checkout' from 3 to 6 replica(s) in namespace 'default'. The state after it could not be read (Kubernetes API error 403 Forbidden). Call list_deployments to check the count."
```

If the connection breaks before Kubernetes has answered the change itself, the tool cannot know, and its error says so: "it may have been made. Look before you repeat it." The Kubernetes client repeats a `DELETE` by itself in such a moment, up to three times by default, so our server allows that only for reads.

Two smaller decisions show in the last lines of the script:

```
to 3:  applied=false outcome="Nothing to do. 'checkout' is already set to 3 replica(s)." writes=[]
to 0:  applied=true blast_radius='Every pod of this deployment. Scaling to 0 stops the deployment entirely and it will serve no traffic.'
```

- **The same count sends no patch.** A model that repeats the call does not write again. That fits the annotation: `scale_deployment` is the one writing tool with `idempotent_hint=True`.
- **Zero is allowed.** Stopping a service that is overloading a database is a legitimate first response. The preview says plainly what it means, and a test checks that the sentence stays.

## 6. Rollback: what goes back, and what does not

A bad deploy often changes several things at once: a new image, a new environment variable, a lower memory limit. In our fake cluster, revision 3 of `checkout` did all three. The tempting repair sends only the old image. This is from [`rollback.py`](codebox), where `target_rs` holds revision 2:

```python
    # An image-only "rollback". This is not a rollback.
    patch_body = {"spec": {"template": {"spec": {"containers": [
        {"name": c.name, "image": c.image} for c in target_rs.spec.template.spec.containers
    ]}}}}
```

By default, `kubectl patch` sends a **strategic merge patch**. It merges the list of containers by `name`, and what the patch does not mention stays. The script does the same merge:

```
revision 3, current:   image=registry.example.com/app:1.4.0 env={'FEATURE_NEW_CART': 'true', 'DB_HOST': 'db-primary'} memory limit=256Mi
revision 2, target:    image=registry.example.com/app:1.3.0 env={'DB_HOST': 'db-primary'} memory limit=512Mi
after the merge:       image=registry.example.com/app:1.3.0 env={'FEATURE_NEW_CART': 'true', 'DB_HOST': 'db-primary'} memory limit=256Mi
```

The old program now runs with the new, broken configuration. Nothing raised an error, and everybody believes that the incident is over.

### Replace the whole template

Sending the complete old template as a strategic merge patch would not help. The list `env` is merged by `name` too, so `FEATURE_NEW_CART` would survive. The other kind, a JSON merge patch, replaces lists whole, but it still keeps every field that the old template does not mention. "Put it back the way it was" needs a replacement. A **JSON Patch**, a list of operations on a document, can say that. `kubectl rollout undo` sends one with two operations, as its source file `rollback.go` shows. The project sends the same two:

```python
    patch = [
        {"op": "replace", "path": "/spec/template", "value": template},
        {"op": "replace", "path": "/metadata/annotations", "value": annotations},
    ]

    await call(
        conn.apps_v1.patch_namespaced_deployment,
        name=deployment_name,
        namespace=namespace,
        body=patch,
        _content_type="application/json-patch+json",
    )
```

In the patch that the fake API server received, the environment variable is gone and the memory limit is back at 512Mi. `test_rollback_replaces_the_whole_pod_template` checks both, and the script prints `restored template equals revision 2's, pod-template-hash aside: True`.

<details>
<summary>Show the patch</summary>

```json
[
  {
    "op": "replace",
    "path": "/spec/template",
    "value": {
      "metadata": {
        "labels": {
          "app": "checkout"
        }
      },
      "spec": {
        "containers": [
          {
            "env": [
              {
                "name": "DB_HOST",
                "value": "db-primary"
              }
            ],
            "image": "registry.example.com/app:1.3.0",
            "name": "app",
            "resources": {
              "limits": {
                "memory": "512Mi"
              },
              "requests": {
                "memory": "256Mi"
              }
            }
          }
        ]
      }
    }
  },
  {
    "op": "replace",
    "path": "/metadata/annotations",
    "value": {
      "deployment.kubernetes.io/revision": "3",
      "kubernetes.io/change-cause": "rollback to revision 2 via k8s-responder: paged at 02:00"
    }
  }
]
```

</details>

Two details are easy to miss:

- **One label is removed.** The Deployment controller, the part of Kubernetes that turns a deployment into ReplicaSets, computes `pod-template-hash` to tell them apart. `kubectl` removes it from the old template too. Nothing is added to the template, so the controller recognises revision 2 and uses its ReplicaSet again.
- **The reason goes into the annotations.** The deployment keeps its own annotations for the revision number, the last-applied configuration and the replica counts, and takes the others from the old ReplicaSet, much as `kubectl` does. Then the project sets `kubernetes.io/change-cause` to the reason that the person typed. The controller copies it to the revision, where `kubectl rollout history` looks first. Only if it finds none there does it show one from the pod template. The model reads the reason too, in the result, so the form asks for nothing confidential.

> **Good to know.** The template passes through the classes of the Python client, and they drop fields that they do not know. We gave the pinned version a template with an invented field, and the field was gone. If your cluster is newer than the client, compare the old and the new revision with `kubectl rollout history --revision`.

### What stays as it is

> **Predict first.** During the incident, somebody scaled `checkout` from 3 to 10, and somebody else edited the ConfigMap, a separate object from which the pods read their settings. Now you approve the rollback to revision 2. What do you have afterwards?
>
> - **A.** Ten replicas, and the edited ConfigMap.
> - **B.** Three replicas, and the edited ConfigMap.
> - **C.** Three replicas, and the ConfigMap as it was at revision 2.

<details>
<summary>Check your prediction</summary>

**A.** A revision records the pod template. The number of replicas is outside it, and the ConfigMap is another object that the template only names. The old program now reads the edited settings.

</details>

![Under a header showing the two operations of one JSON Patch, replace /spec/template and replace /metadata/annotations, two equal columns. Restored: the images of every container, command, arguments and environment variables, resource limits and probes, volumes and security settings, the template's own labels and annotations, and most annotations of the Deployment. Not restored: spec.replicas, deployment-level fields such as spec.strategy, the Deployment's labels and its annotations for revision, last-applied and replica counts, the ConfigMaps, Secrets and autoscaler that the template only references, and anything else outside the Deployment, such as the schema of a database. A bottom band shows that both lists are returned with every rollback result, and the replica warning only with an applied one.](diagrams/02-rollback-scope.svg)

*A bad deploy may have touched both columns. The rollback repairs the left one.*

The tool puts this list into every result, and adds the warning when it has applied the rollback:

```
not_restored:
  - spec.replicas: the replica count lives outside the pod template and is left exactly where it is, including if something scaled it during the incident
  - deployment-level fields such as spec.strategy, minReadySeconds, progressDeadlineSeconds, and revisionHistoryLimit
  - labels on the Deployment object itself, and its revision, last-applied-configuration and replica-count annotations, which keep their current values
  - objects the template only references: ConfigMaps, Secrets, PersistentVolumeClaims, Services, Ingresses, and any HorizontalPodAutoscaler
  - anything changed outside this Deployment, such as the schema of a database
warnings: ['spec.replicas was left at 3. A rollback does not restore the replica count.']
```

Take the last item seriously. If the deploy also changed that schema, a rollback puts old code in front of the new schema. That can be worse than the fault you had.

## 7. The ReplicaSet ownership trap

Where does the old template come from? For each recent revision of a deployment, Kubernetes keeps a ReplicaSet with the template of that revision, by default for ten old ones. So the tool has to find the right ReplicaSet. The obvious way is the deployment's own label selector, `app=checkout`. [`rollback.py`](codebox) prints what it returns:

```
label selector app=checkout returns: ['checkout-canary-2x (rev 2)', 'checkout-1a (rev 1)', 'checkout-2b (rev 2)', 'checkout-3c (rev 3)', 'checkout-canary-9z (rev 9)']
owned by checkout (controller uid):  ['checkout-1a (rev 1)', 'checkout-2b (rev 2)', 'checkout-3c (rev 3)']
```

**A label is not an owner.** `checkout-canary` is a second deployment, a small trial of the next version, and it carries the same label. The Kubernetes documentation advises against such an overlap, and nothing stops you from creating one. Here the canary's revision 2 even comes first in the list, exactly where a careless lookup finds "the previous revision".

The reliable link is the **owner reference**, which Kubernetes writes into each ReplicaSet that the Deployment controller creates. The filter in [`remediate.py`](codebox) reads it:

```python
    owned = []
    for rs in replica_sets:
        for ref in (rs.metadata.owner_references or []):
            if not getattr(ref, "controller", False):
                continue
            if ref.kind != "Deployment":
                continue
            # Match on uid when both sides have one; uid is unique across
            # deletions and recreations, where a name is not.
            if uid and getattr(ref, "uid", None):
                if ref.uid == uid:
                    owned.append(rs)
                    break
            elif ref.name == name:
                owned.append(rs)
                break
    return owned
```

What does the filter save us from? The script switches it off for one call:

```
applied=true from_revision=3 to_revision=2 restored_images=['registry.example.com/canary:9.9.9']
```

`checkout` now runs the canary's image, and the tool reports success. The bug does not fail. It succeeds at the wrong thing.

[`ownership_mutant.py`](codebox) checks that the tests would notice. It runs the whole suite twice, the second time without the filter:

```
== the suite as published: exit code 0 ==
110 passed
== the suite with owned_replica_sets as a pass-through: exit code 1 ==
11 failed, 99 passed
FAILED tests/test_server.py::test_rollout_history_only_lists_replicasets_this_deployment_owns
FAILED tests/test_server.py::test_rollback_picks_the_owned_previous_revision
FAILED tests/test_server.py::test_rolling_back_to_another_deployments_revision_is_refused
FAILED tests/test_server.py::test_rollback_replaces_the_whole_pod_template
```

The other seven are tests of the rollback too.

With the filter in place, `get_rollout_history` returns `[3, 2, 1]` for `checkout`. A revision that belongs to somebody else is refused, before anybody is asked:

```
rollback to revision 9: isError=true "Error executing tool rollback_deployment: Refused. Revision 9 is not in the history of 'checkout'. Available revisions: 3, 2, 1."
```

### And if the cluster moves while you read?

The right deployment, the right history, and a yes from a person. Is that enough? Take a simpler tool than ours. It asks: "Roll checkout back to the revision before the current one?" After the yes, it works out which revision that is.

> **Predict first.** `checkout` is at revision 3, which is faulty. You have this question on the screen. While you read, a colleague deploys a repair, revision 4, and it works. You say yes. Which template does `checkout` have afterwards?
>
> - **A.** That of revision 2, the last good one when you were asked.
> - **B.** That of revision 4, because the server sees that the cluster has changed.
> - **C.** That of revision 3, the faulty one.

<details>
<summary>Check your prediction</summary>

**C.** The tool looks up "the revision before the current one" when it acts. By then the current one is 4. B sounds reasonable, but the text of the question is the same as before, so the yes still counts.

</details>

[`moving_target.py`](codebox) plays it on a throwaway server:

```
asked:  roll checkout back to the revision before the current one
        applied=true from_revision=4 to_revision=3 restored_images=['registry.example.com/app:1.4.0']
```

![Two rows show the revisions of checkout as cards. In the upper row, while you read, revision 3 is current and faulty, and an arrow marks revision 2 as the one before. In the lower row, when the tool acts, a colleague has deployed revision 4, which is now current, and the arrow marks the faulty revision 3 as the one before. A line below gives the result: applied true, from revision 4, to revision 3.](diagrams/04-the-one-before.svg)

*The words in the question did not change. What they point at did.*

In the operating theatre, nobody reads aloud "the other knee, as discussed". A question has to hold still, and it also has to name the thing itself.

So the project looks before it asks. One resolver, `find_rollback_target`, finds the revision, and the next one writes its number and its images into the question. With the same deploy, the user is asked twice:

```
asked:  go back to revision 2 (app: registry.example.com/app:1.3.0)  -> yes
asked:  go back to revision 3 (app: registry.example.com/app:1.4.0)  -> no
        Not applied. The user declined to approve rolling checkout back to revision 3.
```

On the retry, the resolvers ran again and found another revision. The text was new, so the first yes no longer counted (Section 3). Pods that come and go do not change this text, so the call does not go round in circles. A client from before revision 2026-07-28 gets no second question, because there the resolvers run once. For it, the tool restores the revision that was approved. In both cases it looks once more before the patch, and refuses if that revision has left the history.

> **Watch out.** The question does not name the version that is being replaced. If you ask for revision 2 by its number, the colleague's repair changes nothing in the text. Your yes counts, and the rollback goes from 4 to 2. And if two revisions differ only in their settings, the question shows the same image for both.

Scaling has a gap of its own. The question says "set spec.replicas to 5". In the same script, the count rose from 3 to 12 while the question was open. The approved call scaled `checkout` *down*, from 12 to 5.

And between the last look and the patch, a small gap remains for all three tools. Kubernetes offers a check for this. Each object has a `resourceVersion` that changes with every write. A client can make its patch depend on the version it has read, and the server then answers a stale one with `409 Conflict`. Our patches do not use it, so the last writer wins.

### The numbers move too

A new revision arises when the pod template changes, and only then. (On a paused deployment, it waits until somebody resumes it.) That has two consequences that surprise people:

- **A restart of the whole deployment counts.** `kubectl rollout restart` writes a timestamp into the template. The result is a new revision with the same program in it.
- **A rollback renumbers.** After a rollback from 3 to 2, the old ReplicaSet becomes revision 4, and there is no revision 2 any more. The oldest revisions go in time too. "The revision before the current one" is now 3, the faulty one, so a second `kubectl rollout undo` leads straight back to the fault. Our tool would ask about revision 3 and show its image. The same happens when one approved retry arrives twice.

`kubectl` refuses to roll back a deployment whose rollouts are paused, because the template would change and no pod. Our resolver refuses too, and names the command that resumes them.

## 8. Blast-radius limits, checked before anyone is asked

Some changes should not reach a person at all. Somebody who approves 500 replicas and is then refused may learn that the questions do not matter. So the limits stand in the resolver, which runs before there is a question:

```python
def confirm_scale(
    deployment_name: str, replicas: int, namespace: str
) -> Elicit[Approval]:
    guard_name("namespace", namespace)
    guard_name("deployment", deployment_name)
    guard_namespace(namespace)
    guard_replicas(replicas)
    return Elicit(
        preview_scale(deployment_name, replicas, namespace).as_question(), Approval
    )
```

If a guard raises, the call is over. [`guards.py`](codebox) tries it with a user who approves everything:

```
-- scale_deployment {'deployment_name': 'checkout', 'replicas': 500}
   isError: true
   text:    Error executing tool scale_deployment: Refusing to scale to 500. The configured maximum is 20. A larger change than this should be made deliberately, by a human, with capacity in mind. Set K8S_RESPONDER_MAX_REPLICAS to raise it.
   questions shown: 0
   kubernetes calls: []
   logged:  INFO Tool 'scale_deployment' failed: <the text above>
```

The model can read the reason because the guards raise `PolicyError`. It is a `ClusterError` and so a `ToolError`, whose message reaches the model ([post 15](mcp-015)). Any other exception would leave only `Error executing tool scale_deployment`.

Does the place matter that much? The script puts the same guard into the body of a throwaway tool. The text of the refusal is identical, and one line differs: `questions shown: 1`. A person was asked in vain.

![Two lanes compare where the same limit runs. The upper lane, crossed out, checks inside the tool body: propose 500, ask the human, the human approves, and the tool refuses anyway. The lower lane, ticked, runs guard_replicas in the resolver before the question is rendered: the call fails with isError, and the box that asks the human is struck through. A table below gives each limit with its default and its environment variable: 20 replicas, kube-system, kube-public and kube-node-lease closed to writes, and 500 log lines and 40,000 log bytes per call. Closing lines say that the namespace list applies to the writing tools only, and that the role of the account decides what it may do in the cluster.](diagrams/03-blast-radius.svg)

*The same limit, before the person or after them.*

The second guard protects namespaces. All three writing tools check it first:

```
   text:    Error executing tool restart_pod: Refusing to change anything in namespace 'kube-system'. Protected namespaces are: kube-node-lease, kube-public, kube-system. Reading these namespaces is still allowed. Set K8S_RESPONDER_PROTECTED_NAMESPACES to change the list.
```

Reading stays allowed, because you may well need to look there.

> **Predict first.** You also want to protect the namespace `payments`. So you start the server with `K8S_RESPONDER_PROTECTED_NAMESPACES=payments`. How many namespaces are protected now?
>
> - **A.** Four.
> - **B.** One.
> - **C.** Three, because the variable needs the full list and is ignored.

<details>
<summary>Check your prediction</summary>

**B.** The variable replaces the list. `kube-system` is open to the writing tools again, and there is no warning.

</details>

```
K8S_RESPONDER_MAX_REPLICAS=50 K8S_RESPONDER_PROTECTED_NAMESPACES=payments gives
   max_replicas=50 protected=['payments']
```

Write the three defaults into the value too. The option `--protect` works the same way, and `--max-replicas` sets the other limit. Both limits are read once, when the server starts.

### What the guards are worth

They catch mistakes. They run in the same process as the tools, and a bug can get past them. The API server knows nothing of our guards, nor of the approval. It checks whether a request is valid and passes its admission rules, and above all what the server's account may do. That last part is **role-based access control** (RBAC), and for these three tools the account needs, on top of the reading rights of post 15:

| Resource | Verb | For |
|---|---|---|
| `pods` | `delete` | restart |
| `deployments/scale` (in `apps`) | `patch` | scale |
| `deployments` (in `apps`) | `patch` | rollback |

Grant them only in the namespaces where you want remediation. If the role does not reach a namespace, a bug in this code cannot change it through this account.

> **Watch out.** Inside a namespace that the role does reach, `patch` on `deployments` is a wide right. It covers the whole object, so whoever uses it can put any image into the template. They can also choose any service account of the namespace for the pods, and so borrow its rights ([RBAC Good Practices](https://kubernetes.io/docs/concepts/security/rbac-good-practices/#workload-creation)). RBAC knows neither "only back to an older revision" nor "at most 20". It can restrict the right to deployments that you name, with `resourceNames`. [Post 19](mcp-019) has the general argument.

## 9. Long rollouts, and why the tasks extension is the wrong tool here

The rollback returns as soon as the API server has accepted the patch and the tool has read the deployment back. That second read compares only the images. The rollout itself takes as long as the deployment's strategy and the readiness probes need, sometimes minutes. The outcome says so:

```
outcome: "Rolled 'checkout' back from revision 3 to 2 in namespace 'default', by replacing the entire pod template. Kubernetes now rolls the pods according to the deployment's strategy; call list_pods and list_deployments to watch it finish. Reason given: paged at 02:00"
```

`list_deployments` shows how far it is. Compare `updated_replicas` and `available_replicas` with `desired_replicas`, and check with `list_pods` that the old pods are gone. The field `degraded` does not answer the question. It says that fewer replicas are ready than desired, and the pods of the faulty revision count as ready too.

Would this be a case for the tasks extension of [post 09](mcp-009), `io.modelcontextprotocol/tasks`? A task fits when the *server* does long work that the client cannot see. Here Kubernetes does the work, and an ordinary tool can read how far it is.

> **Watch out.** "Applied" means that the cluster has accepted the change. It does not mean that the change helped. If the image of the old revision can no longer be pulled, the tool reports a successful rollback, and the service stays as broken as before. `degraded` may even be false, because the old pods still run. Wait, then diagnose again with the tools of post 15.

## 10. When not to build this

**When the same fix is always right.** If a pod needs a restart under a known condition, that is a job for a controller, a liveness probe or a `restartPolicy`. It should run without a person and without a model.

**When nobody will read the question.** At the end of a long session, a person may approve whatever appears. A question means something when it is rare, specific, and expected.

**When the change does not fit into the question.** If seven short fields cannot describe a change, nobody can judge it in a few seconds, and asking turns a decision into a reflex.

## 11. Make it run: the suite and the scripts behind this post

The tests of the project from [post 15](mcp-015) cover both posts and need no Kubernetes:

```
tests\test_diagnose.py ........................                          [ 21%]
tests\test_server.py ................................................... [ 68%]
...................................                                      [100%]

============================= 110 passed in 4.54s =============================
```

The tests run the whole approval loop, because the person is a callback: `answering()` in [`test_server.py`](codebox) builds a client whose user always gives the same answer. One test is worth copying. `test_every_write_tool_requires_an_answer_before_it_acts` declines each of the three writing tools and checks that nothing was deleted or patched.

Seven scripts print what this post quotes. They need no network and change no file of the project:

- [`approval_wire.py`](codebox): the schemas, the messages, and a client that cannot ask (Section 2).
- [`preview_answers.py`](codebox): the question, four answers, and the question that moves (Section 3).
- [`restart_scale.py`](codebox): refusals and second reads (Sections 4 and 5).
- [`rollback.py`](codebox): the patch, its scope, and the owner (Sections 6, 7 and 9).
- [`ownership_mutant.py`](codebox): the tests without the filter (Section 7).
- [`moving_target.py`](codebox): a cluster that changes under the question (Sections 4 and 7).
- [`guards.py`](codebox): the limits and their place (Section 8).

The versions were `mcp 2.3.0, kubernetes 36.0.3, Python 3.12.12`.

To try it for real, use a small cluster on your own machine. Create a deployment `checkout` and a second one with the same label, and change the image of the first one twice. Then scale it through a connected host, decline a second change, roll it back, and ask for 500 replicas.

## Case file: the night buses that kept the wrong timetable

Now somebody else has said yes, and you find out to what. The company, its people, and its numbers are invented.

A company runs the night buses of a region. The signs at its stops read their times from a deployment called `timetable`. At ten to one, a new version goes live, revision 14, and the signs begin to show daytime buses. At ten past one, Jonas, who is on call, tries `kubectl rollout restart`. Nothing improves. At a quarter past, the assistant proposes a rollback of `timetable`. It uses the company's own server, which works like ours, except that its question names no revision. Sanne, the dispatcher, reads "roll back to the revision before the current one", thinks of yesterday's version, and approves. The result says `applied: true`. The signs are still wrong, and you are called.

> **Case question 1.** What did the approved rollback most likely do?
>
> - **A.** It put back the old image and kept the faulty settings.
> - **B.** It took the template of another deployment with the same label.
> - **C.** It went from revision 15 to revision 14.

<details>
<summary>Check your answer</summary>

**C.** The restart had made a revision of its own, number 15, with the same faulty program. The one before it was 14, also faulty. Everything worked as asked, and the result even said so: `from_revision` 15, `to_revision` 14. Nobody read past `applied: true`. A does not fit, because the tool replaces the whole template like ours, and B does not, because it checks the owner.

</details>

You call `get_rollout_history`. Its newest entries are 16, 15, 13, and 12, and 16 is the current one.

> **Case question 2.** Yesterday's version was number 13. What do you ask the assistant for?
>
> - **A.** A rollback with `revision` set to 13, after a look at its image in the list.
> - **B.** The same rollback once more, because it goes one step further back.
> - **C.** A restart of the pods, so that they pick up the rollback.

<details>
<summary>Check your answer</summary>

**A.** Then it no longer matters what stands "before the current one". B would go from 16 to 15, which is the faulty program again: the rollback gave revision 14 the new number 16. C starts the same template once more, as Jonas did.

</details>

At half past one, the signs are right. In the morning, the company wants to change its server, so that a dispatcher sees what they approve.

> **Case question 3.** Which proposal do you support?
>
> - **A.** Ask two dispatchers, because two people see more than one.
> - **B.** Look up the revision number and its image before asking, and write both into the question.
> - **C.** Add the time and the number of running pods to the question, so that it is up to date.

<details>
<summary>Check your answer</summary>

**B.** Sanne would have read "revision 14" and its image, and could have said "wait". This question does look something up, and that works, because the number and the image hold still unless somebody deploys. If somebody does, the text changes, the old yes no longer counts, and the person is asked again (Section 3). The tool must then use the number from the question, and not look up "the one before" once more. With A, two people read the same vague words. With C, the text changes on nearly every round, so hardly any yes would count.

</details>

<details>
<summary>Close the case</summary>

Sanne did nothing wrong, and neither did the approval: it did what it said. "The one before" was simply not the one that Sanne had in mind. The server gets proposal B, and until then the assistant is told to pass a revision number every time. A small gap remains between the last look and the patch (Section 7).

</details>

## Common pitfalls

A last look at the traps, each of which you have now met:

1. A question that contains a live reading, so that no yes ever counts.
2. A question that names a position, such as "the one before", instead of the thing itself.
3. A rollback of the image alone, or of the whole template by a strategic merge.
4. Finding the old revision by its label, without looking at the owner.
5. Taking `applied: true` or an early second read for proof that the change has worked.
6. Trusting the guards, and giving the account more rights than the three tools need.

## Further reading

- Specification, [*"Multi Round-Trip Requests"*](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/mrtr), revision 2026-07-28: the `input_required` result, the retry, and the rule about undeclared capabilities.
- Specification, [*"Elicitation"*](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation), revision 2026-07-28: form mode, and the three actions.
- Specification, [*"Tools"*](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), revision 2026-07-28: untrusted annotations, and the advice that clients should ask before sensitive operations. The sentence quoted in Section 2 is on the [*"Schema"*](https://modelcontextprotocol.io/specification/2026-07-28/schema) page.
- Hungerford, O., Morrow, S., and Chang, L., [*"Tool Annotations as Risk Vocabulary: What Hints Can and Can't Do"*](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/) (2026-03-16), Model Context Protocol blog: what `destructiveHint` can do, and what it cannot.
- Kubernetes, [*"Rolling Back a Deployment"*](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/#rolling-back-a-deployment): when a revision arises, why only the pod template goes back, and where the change cause comes from.
- [kubectl source](https://github.com/kubernetes/kubectl/tree/master/pkg/polymorphichelpers), `pkg/polymorphichelpers/rollback.go` and `history.go`: the two operations, the annotations that stay, and the refusal for a paused deployment.
- Kubernetes, [*"Update API Objects in Place Using kubectl patch"*](https://kubernetes.io/docs/tasks/manage-kubernetes-objects/update-api-object-kubectl-patch/): how a strategic merge patch merges containers by `name`.
- Kubernetes, [*"Owners and Dependents"*](https://kubernetes.io/docs/concepts/overview/working-with-objects/owners-dependents/): the owner reference.
- Kubernetes, [*"Kubernetes API Concepts"*](https://kubernetes.io/docs/reference/using-api/api-concepts/): `resourceVersion`, and patches that depend on it.
- Kubernetes, [*"Horizontal Pod Autoscaling"*](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/): the interval of 15 seconds, and the five minutes that it looks back before it scales down.
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), release 2.3.0: `Resolve`, `Elicit`, `ElicitationResult`, `ToolError`, and `Client` with an `elicitation_callback`.

## What to read next

- **[Post 17 - Project 3: A deep research browser](mcp-017):** the next project, where the hard part is to throw away most of a web page before it reaches the model's context.
- **[Post 14 - Project 1: Writes, transactions, and an audit trail](mcp-014):** the same propose, preview, approve on a database, with the audit trail that this server does not keep.
