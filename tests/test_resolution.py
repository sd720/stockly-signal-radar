from backend.config_loader import load_icp_config
from backend.models import RawDocument
from backend.resolution.company_resolver import CompanyResolverAndFilter, canonicalize_company_name


def test_company_name_canonicalization_merges_variants():
    assert canonicalize_company_name("ACME Mfg. Inc.") == canonicalize_company_name("Acme Manufacturing")
    assert canonicalize_company_name("Thermon Group Holdings, Inc.") == canonicalize_company_name("Thermon")


def test_resolve_merges_across_sources():
    resolver = CompanyResolverAndFilter(load_icp_config())
    docs = [
        RawDocument(
            doc_id="1",
            source_name="greenhouse",
            source_type="job_posting",
            source_url="https://boards.greenhouse.io/acme/jobs/1",
            company_raw="ACME Mfg. Inc.",
            domain_hint="acmemfg.com",
            location_raw="Austin, TX",
            title="Material Planner",
            text="Prepare daily shortage report",
            fetched_at="2026-12-04T00:00:00Z",
        ),
        RawDocument(
            doc_id="2",
            source_name="sec_edgar",
            source_type="sec_filing",
            source_url="https://sec.gov/1",
            company_raw="Acme Manufacturing",
            domain_hint="acmemfg.com",
            location_raw="Austin, TX",
            title="Acme 10-K",
            text="Improve inventory turns and free up working capital",
            fetched_at="2026-12-04T00:00:00Z",
        ),
    ]
    buckets, dropped, resolved = resolver.resolve_documents(docs)
    assert len(buckets) == 1
    assert dropped == 0
    assert resolved == 0
    bucket = next(iter(buckets.values()))
    assert len(bucket["docs"]) == 2


def test_staffing_agency_dropped_or_resolved():
    resolver = CompanyResolverAndFilter(load_icp_config())
    unresolved_doc = RawDocument(
        doc_id="s1",
        source_name="greenhouse",
        source_type="job_posting",
        source_url="https://example.com/s1",
        company_raw="Aerotek",
        location_raw="Columbus, OH",
        title="Material Planner",
        text="Confidential manufacturing client needs a planner.",
        fetched_at="2026-12-04T00:00:00Z",
    )
    resolved_doc = RawDocument(
        doc_id="s2",
        source_name="greenhouse",
        source_type="job_posting",
        source_url="https://example.com/s2",
        company_raw="Actalent",
        location_raw="Columbus, OH",
        title="Material Planner",
        text="Recruiting on behalf of our client, Buckeye Valve Corp is seeking a Material Planner.",
        fetched_at="2026-12-04T00:00:00Z",
    )
    buckets, dropped, resolved = resolver.resolve_documents([unresolved_doc, resolved_doc])
    assert dropped == 1
    assert resolved == 1
    assert len(buckets) == 1
    assert "buckeye valve" in next(iter(buckets.keys()))
