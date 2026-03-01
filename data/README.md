# VCF Data for Validation

Place ClinVar and 1000 Genomes VCF files here for the Time Machine and stress-test pipelines.

## Phase 1: ClinVar Time Machine

Use the **exact file URLs** below (not the directory URL), or you may get an HTML/XML index page instead of the binary.

- **Historical (2020 VUS):**  
  Direct file URL:  
  `https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/archive_2.0/2020/clinvar_20201219.vcf.gz`  
  Save as: `clinvar_2020.vcf.gz`

- **Current (ground truth):**  
  `https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz`  
  Save as: `clinvar_current.vcf.gz`

```bash
cd data
# 2020 archive (must use direct file URL; -L follows redirects, -o saves with chosen name)
curl -L -o clinvar_2020.vcf.gz "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/archive_2.0/2020/clinvar_20201219.vcf.gz"
# Current release
curl -L -o clinvar_current.vcf.gz "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz"
```

Then run `file clinvar_2020.vcf.gz clinvar_current.vcf.gz` — both should report "gzip" or "BGZF", not "XML" or "HTML".

## Phase 2: 1000 Genomes stress test

- Get a whole-exome or multi-sample VCF from the **IGSR Data Portal**:  
  https://www.internationalgenome.org/data  
  (e.g. search for sample **HG00096** or use a chromosome VCF from the FTP.)  
- FTP: `http://ftp.1000genomes.ebi.ac.uk/vol1/ftp/`  
- Save your chosen VCF (e.g. `1000g_sample.vcf.gz`) in this directory for the upload endpoint or stress script.
