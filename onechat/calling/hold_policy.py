"""Participant-owned, revisioned hold state. Connected capacity is retained."""
def projection(doc, role):
    if role not in ("caller", "callee"):
        raise ValueError("Invalid participant")
    other="callee" if role=="caller" else "caller"
    return {"self_held":bool(doc.get(role+"_held") or 0),
            "peer_held":bool(doc.get(other+"_held") or 0),
            "hold_revision":int(doc.get("hold_revision") or 0)}

def change(doc,role,held,revision):
    if role not in ("caller","callee") or doc.get("status")!="Connected":
        raise ValueError("Call not connected")
    if isinstance(held,(bool,int,str)) and str(held) in ("0","1","True","False"):
        desired=int(str(held) in ("1","True"))
    else:
        raise ValueError("Invalid hold value")
    if isinstance(revision,bool) or not isinstance(revision,(int,str)) or not str(revision).isascii() or not str(revision).isdigit() or len(str(revision))>10:
        raise ValueError("Invalid hold revision")
    current=int(doc.get("hold_revision") or 0)
    # Stale requests are no-ops; return current projection for a safe retry.
    if int(revision)!=current or int(doc.get(role+"_held") or 0)==desired:
        return {}
    if current>=2147483647:
        raise ValueError("Hold revision exhausted")
    return {role+"_held":desired,"hold_revision":current+1}
