# fix_imports.ps1
# Rewrites every Python file under app/ to point at the new module paths
# after the folder reorganization. Back up app/ first.

$ErrorActionPreference = "Continue"

# The move map. Old module path -> new module path.
$map = [ordered]@{
    # Routers
    "app.auth_api"                     = "app.routers.auth_api"
    "app.workspace_api"                = "app.routers.workspace_api"
    "app.candidate_domains_api"        = "app.routers.candidate_domains_api"
    "app.shared_api"                   = "app.routers.shared_api"
    "app.v16_workflows_api"            = "app.routers.v16_workflows_api"
    "app.v16_evolution_api"            = "app.routers.v16_evolution_api"

    # Classification
    "app.ai_classifier"                = "app.services.classification.ai_classifier"
    "app.application_channels"         = "app.services.classification.application_channels"
    "app.compensation"                 = "app.services.classification.compensation"
    "app.opportunity_taxonomy"         = "app.services.classification.opportunity_taxonomy"
    "app.scoring"                      = "app.services.classification.scoring"

    # Discovery
    "app.company_intelligence"         = "app.services.discovery.company_intelligence"
    "app.company_site_discovery"       = "app.services.discovery.company_site_discovery"
    "app.discovery_intelligence"       = "app.services.discovery.discovery_intelligence"
    "app.global_source_registry"       = "app.services.discovery.global_source_registry"
    "app.source_operations"            = "app.services.discovery.source_operations"
    "app.sources"                      = "app.services.discovery.sources"

    # Candidate
    "app.candidate_profile"            = "app.services.candidate.candidate_profile"
    "app.coherence"                    = "app.services.candidate.coherence"
    "app.preferences"                  = "app.services.candidate.preferences"
    "app.profile"                      = "app.services.candidate.profile"
    "app.region_intelligence"          = "app.services.candidate.region_intelligence"
    "app.regional_identity"            = "app.services.candidate.regional_identity"

    # Application
    "app.assets"                       = "app.services.application.assets"
    "app.evidence_service"             = "app.services.application.evidence_service"
    "app.evidence_storage"             = "app.services.application.evidence_storage"
    "app.generator"                    = "app.services.application.generator"
    "app.integrity"                    = "app.services.application.integrity"
    "app.orchestration"                = "app.services.application.orchestration"

    # Intelligence
    "app.global_market"                = "app.services.intelligence.global_market"
    "app.globalization"                = "app.services.intelligence.globalization"
    "app.intelligence_engine"          = "app.services.intelligence.intelligence_engine"

    # Integrations
    "app.browser_assistant"            = "app.services.integrations.browser_assistant"
    "app.cloudinary_storage"           = "app.services.integrations.cloudinary_storage"
    "app.gmail_service"                = "app.services.integrations.gmail_service"
    "app.upload_security"              = "app.services.integrations.upload_security"

    # Persistence
    "app.firebase_runtime"             = "app.services.persistence.firebase_runtime"
    "app.firebase_sync"                = "app.services.persistence.firebase_sync"
    "app.firestore_candidate_domains"  = "app.services.persistence.firestore_candidate_domains"
    "app.firestore_database"           = "app.services.persistence.firestore_database"
    "app.firestore_discovery"          = "app.services.persistence.firestore_discovery"
    "app.firestore_repositories"       = "app.services.persistence.firestore_repositories"
    "app.firestore_shared"             = "app.services.persistence.firestore_shared"

    # Workers
    "app.worker"                       = "app.workers.worker"
    "app.v16_worker"                   = "app.workers.v16_worker"
    "app.v16_maintenance"              = "app.workers.v16_maintenance"

    # Legacy
    "app.database"                     = "app.legacy.database"
    "app.models"                       = "app.legacy.models"

    # Config
    "app.config"                       = "app.core.config"
}

$files = Get-ChildItem -Path "app" -Filter *.py -Recurse -File
$changed = 0
$untouched = 0
$failed = 0

foreach ($file in $files) {
    try {
        $original = Get-Content -Raw -LiteralPath $file.FullName

        if ($null -eq $original -or $original.Length -eq 0) {
            Write-Host "Skipped (empty): $($file.FullName)"
            $untouched++
            continue
        }

        $updated = $original

        foreach ($old in $map.Keys) {
            $new = $map[$old]
            $escaped = [regex]::Escape($old)

            $updated = [regex]::Replace(
                $updated,
                "from\s+$escaped(?=\s)",
                "from $new"
            )
            $updated = [regex]::Replace(
                $updated,
                "import\s+$escaped(?=\s|$)",
                "import $new"
            )
            $updated = [regex]::Replace(
                $updated,
                "from\s+$escaped\.(?=\w)",
                "from $new."
            )
            $updated = [regex]::Replace(
                $updated,
                "import\s+$escaped\.(?=\w)",
                "import $new."
            )
        }

        if ($updated -ne $original) {
            Set-Content -LiteralPath $file.FullName -Value $updated -NoNewline
            Write-Host "Updated: $($file.FullName)"
            $changed++
        } else {
            $untouched++
        }
    }
    catch {
        Write-Host "FAILED: $($file.FullName)" -ForegroundColor Red
        Write-Host "  $($_.Exception.Message)" -ForegroundColor Red
        $failed++
    }
}

Write-Host ""
Write-Host "Done. $changed updated, $untouched untouched, $failed failed."