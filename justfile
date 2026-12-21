set shell := ["bash", "-euo", "pipefail", "-c"]

site_dir := "site"

# ModalAtlas

atlas_dir := "modalatlas"
atlas_ttl_dir := atlas_dir / "ttl"
atlas_schema := atlas_dir / "schema.yaml"
atlas_models := atlas_dir / "models.yaml"
atlas_validate_config := atlas_dir / "linkml-validate.yaml"

atlas_schema_owl := atlas_ttl_dir / "schema.owl.ttl"
atlas_models_ttl := atlas_ttl_dir / "models.ttl"

default:
    @just --list

validate-atlas:
    linkml-validate --config {{atlas_validate_config}} -s {{atlas_schema}} -C ModelsContainer {{atlas_models}}

build-atlas-ttl: validate-atlas
    mkdir -p {{atlas_ttl_dir}}
    gen-owl {{atlas_schema}} > {{atlas_schema_owl}}
    linkml-convert -s {{atlas_schema}} -C ModelsContainer {{atlas_models}} -o {{atlas_models_ttl}}

# Leaderboards

# Transcribe the DVPS-FM-v1 model card tables into results/ (card: path to its README.md)
card-to-summary card revision="aa7294a0d721cbcbc6d7e53d9148772ced842797":
    python -m modalboard.leaderboards.card {{card}} --repo dvps/dvps-fm-v1 --revision {{revision}} \
        --column "Qwen2.5-Omni-7B=dvps:qwen25Omni7b" --column "DVPS-FM-v1=dvps:dvpsFmV1"

# Website

site: validate-atlas
    python -m modalboard.build --out {{site_dir}}

serve port="8000": site
    python -m http.server {{port}} -d {{site_dir}}

# Shared

clean:
    rm -rf {{site_dir}}
    rm -rf {{atlas_ttl_dir}}
