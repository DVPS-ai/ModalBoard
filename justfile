set shell := ["bash", "-euo", "pipefail", "-c"]

site_dir := "site"

# ModalAtlas

atlas_dir := "modalatlas"
atlas_ttl_dir := atlas_dir / "ttl"
atlas_schema := atlas_dir / "schema.yaml"
atlas_descriptors := atlas_dir / "descriptors.yaml"
atlas_modalities := atlas_dir / "modalities.yaml"
atlas_models := atlas_dir / "models.yaml"
atlas_validate_config := atlas_dir / "linkml-validate.yaml"

atlas_schema_owl := atlas_ttl_dir / "schema.owl.ttl"
atlas_descriptors_ttl := atlas_ttl_dir / "descriptors.ttl"
atlas_modalities_ttl := atlas_ttl_dir / "modalities.ttl"
atlas_models_ttl := atlas_ttl_dir / "models.ttl"

default:
    @just --list

validate-atlas:
    linkml-validate --config {{atlas_validate_config}} -s {{atlas_schema}} -C DescriptorsContainer {{atlas_descriptors}}
    linkml-validate --config {{atlas_validate_config}} -s {{atlas_schema}} -C ModalitiesContainer {{atlas_modalities}}
    linkml-validate --config {{atlas_validate_config}} -s {{atlas_schema}} -C ModelsContainer {{atlas_models}}

build-atlas-ttl: validate-atlas
    mkdir -p {{atlas_ttl_dir}}
    gen-owl {{atlas_schema}} > {{atlas_schema_owl}}
    linkml-convert -s {{atlas_schema}} -C DescriptorsContainer {{atlas_descriptors}} -o {{atlas_descriptors_ttl}}
    linkml-convert -s {{atlas_schema}} -C ModalitiesContainer {{atlas_modalities}} -o {{atlas_modalities_ttl}}
    linkml-convert -s {{atlas_schema}} -C ModelsContainer {{atlas_models}} -o {{atlas_models_ttl}}

# Leaderboards (planned, see leaderboards/README.md)

# Website

site: validate-atlas
    python -m modalboard.build --out {{site_dir}}

serve port="8000": site
    python -m http.server {{port}} -d {{site_dir}}

# Shared

clean:
    rm -rf {{site_dir}}
    rm -rf {{atlas_ttl_dir}}
