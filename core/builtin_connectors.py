"""Metadata-only catalogue. No network requests, credentials or uploads occur."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Resource:
    resource_id: str
    name: str
    url: str
    category: str
    status: str
    permissions: tuple[str,...]
    privacy_note: str

RESOURCES=(
 Resource("awesome-rea","Awesome Reverse Engineering Anything","https://github.com/awesomerea/awesome-rea","learning","read_only_catalog",("catalog.read",),"Curated links only; verify each linked project's provenance and license."),
 Resource("hackers-arise","Hackers-Arise Articles","https://hackers-arise.com/articles","learning","read_only_catalog",("catalog.read",),"Article links only; exercises stay in authorized labs."),
 Resource("world-monitor","World Monitor","https://www.worldmonitor.app","public_osint","read_only_catalog",("catalog.read",),"Public feeds may contact upstream providers; review AGPL-3.0 obligations."),
 Resource("gods-eye-view","God's Eye View","https://godseyeview.ai","geospatial_visualization","read_only_catalog",("catalog.read",),"Public-data visualization only; no individual tracking or safety-critical use."),
 Resource("make","Make","https://www.make.com","automation","disabled_pending_review",(),"Cloud workflows may process transferred data; verify free API and consent."),
 Resource("viralityai","ViralityAI","https://viralityai.net","content_analysis","disabled_pending_review",(),"No media upload before current retention and free API terms are verified."),
 Resource("munch","Munch Studio","https://www.munchstudio.com","media_repurposing","disabled_paid_or_unverified",(),"Paid plans/trial risk; no paid trial or auto-conversion."),
 Resource("vslabs-ai","VSLabs AI","https://vslabs.ai","media_ai","quarantined_unverified",(),"Operator, API, privacy terms and retention remain unverified."),
 Resource("playto","Playto","https://playto.so","payments_or_creator_tools","quarantined_identity_mismatch",(),"Current site purpose differs from historical descriptions; no payment integration."),
)
def list_resources(): return RESOURCES
def get_resource(resource_id: str)->Resource:
    for item in RESOURCES:
        if item.resource_id==resource_id: return item
    raise KeyError(f"Unknown resource: {resource_id}")
