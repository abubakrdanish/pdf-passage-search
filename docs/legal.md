# Source, robots.txt and terms of use

Read on **2 December 2026** (AEDT), before downloading any article.

## Decision

**Source: the PubMed Central Open Access Subset, retrieved through the PMC Cloud Service** (S3 bucket `pmc-oa-opendata`, read anonymously over plain HTTPS at `https://pmc-oa-opendata.s3.amazonaws.com/`).

What I found, and why this channel:

1. **The classic PMC OA FTP bulk files no longer exist.** PMC's FTP page says: *"All legacy PMC Article Dataset files on the FTP and Cloud Services were removed the week of August 24, 2026."* The OA Web Service API was also retired on 25 Aug 2026. The FTP host's `robots.txt` is `Disallow: /` for all user agents anyway. Nothing was downloaded from `ftp.ncbi.nlm.nih.gov`.
2. **PMC names the Cloud Service as an authorised channel for automated retrieval.** The OA Subset page lists it first among *"the only services that may be used for automated retrieval of PMC content"*. The bucket is *"freely accessible on Amazon Web Services (AWS), without charge, through either an HTTPS or S3 URL, and without any log-in requirement"*. It is **not** requester-pays: NLM pays through the AWS Open Data Sponsorship Program. No AWS account, no credentials, no AWS CLI and no cloud compute were used. It is a plain HTTPS download to this laptop, which fits "no paid services, no cloud, no new accounts".
3. **PDFs are explicitly in scope.** The PMC AWS FAQ answers *"Is there a way to get all the article PDFs easily?"* by pointing to this pipeline.
4. **The main PMC website was not used for downloads.** Its copyright notice prohibits *"Systematic downloading of batches of articles from the main PMC web site, in any way"*, even though `pmc.ncbi.nlm.nih.gov/robots.txt` allows `/articles/`. I only read the documentation pages, which robots.txt allows (`/tools/`, `/about/`), at a pace above the 1 s crawl-delay.
5. **E-utilities were not used.** Sampling uses the bucket's own daily S3 inventory, so no search API was needed.
6. **arXiv was not considered further.** PMC worked, and arXiv's bulk S3 is requester-pays (it costs money).

`https://pmc-oa-opendata.s3.amazonaws.com/robots.txt` returns HTTP 404, so the bucket host has no robots.txt. Its terms are in the bucket `README.txt`, quoted in full below.

### How the terms are honoured

- **Selection.** Only article versions with `is_pmc_openaccess: true` in their own JSON metadata, and with a `pdf_url`, are kept. Author manuscripts that are not in the OA Subset are excluded.
- **Politeness.** At most 4 concurrent HTTPS connections, a 0.1 s pause before each metadata request, and a descriptive User-Agent (`pdf-passage-search-research/0.1 (one-off academic measurement)`). Every file is cached on disk and never re-downloaded. Download stops at 2,500 PDFs or 4.8 GB, whichever comes first.
- **Attribution.** NLM is acknowledged in the README as the source, with the citation the dataset asks for.
- **Redistribution.** The PDFs and the extracted text are **not redistributed**: they are gitignored. The repo commits only metrics, per-article statistics, and the 10-word query phrases (short excerpts). Licences vary per article and are recorded per article in `results/articles.csv`.
- **Trademark.** No PMC wordmark or logo is used, and no endorsement by NLM, NIH or HHS is claimed or implied.

**Citation, as requested by the dataset:** NIH NLM NCBI PubMed Central (PMC) Article Datasets - Full-Text Biomedical and Life Sciences Journal Articles on AWS was accessed on 2 December 2026 from https://registry.opendata.aws/ncbi-pmc.

---

# Appendix: text as read (verbatim)

The sections below are the pages exactly as fetched on 2026-12-02. The robots.txt files are byte-for-byte. The HTML pages were reduced to their visible `<main>` text by stripping tags, with no other edits.

## `https://ftp.ncbi.nlm.nih.gov/robots.txt`
```
User-agent: *
Disallow: /
```

## `https://pmc.ncbi.nlm.nih.gov/robots.txt`
```
User-agent: *
Crawl-delay: 1
Allow: /$
Allow: /about/
Allow: /articles/
Allow: /sitemap/
Allow: /tools/
Allow: /pub/
Allow: /api/
Allow: /tagging-guidelines/
Disallow: /

Sitemap: https://pmc.ncbi.nlm.nih.gov/sitemap/

```

## `https://www.ncbi.nlm.nih.gov/robots.txt` (first block, `User-agent: htdig/3.1.6`; the file repeats similar blocks per agent; not a host used)
```
# robots.txt - robot exclusion file - back-end server version - no robots!
# ========================================================================
User-agent: htdig/3.1.6
Disallow: /cgi-bin
Disallow: /entrez
Disallow: /stat
Disallow: /COG
Disallow: /Entrez
Disallow: /mailman
Disallow: /myncbi
Disallow: /sutils
Disallow: /Taxonomy/Selector
Disallow: /Taxonomy/CommonTree
Disallow: /entrez/sutils
Disallow: /mapview
Disallow: /blast/BlastAlign.cgi 
Disallow: /blast/bl2seq/wblast2.cgi
Disallow: /portal
Disallow: /pmc/utilities/
Disallow: /pmc/issues/
Disallow: /pmc/articles/
Disallow: /pmc/ivip/
Disallow: /pmc/articlerender.fcgi
Disallow: /pmc/pagerender.fcgi
Disallow: /pmc/picrender.fcgi
Disallow: /pmc/tocrender.fcgi
Disallow: /pmc/*report=
Disallow: /pmc/*page=
Disallow: /pmc/articles/*/citedby/
Disallow: /pmc/publisherportal/api/
Disallow: /pmc/publisherportal/application/
Disallow: /pmc/publisherportal/download
Disallow: /pmc/publisherportal/journalmanager/
Disallow: /labs/pmc/
Disallow: /geo/tools
Disallow: /geo/browse 
Disallow: /projects/geo/tools
Disallow: /geo/download
Disallow: /projects/geo/download
Disallow: /projects/gtr/gt
Disallow: /Structure/flink/flink.cgi
Disallow: /Structure/vast/vastsrv.cgi
Disallow: /viewvc
Disallow: /sars-cov-2

```

## `https://pmc-oa-opendata.s3.amazonaws.com/robots.txt`

HTTP 404: no robots.txt.

## https://pmc-oa-opendata.s3.amazonaws.com/README.txt (bucket terms and documentation, in full)
```text
=======================================================================
NIH NLM NCBI PubMed Central (PMC) Article Datasets - 
Full-Text Biomedical and Life Sciences Journal Articles on AWS
=======================================================================

1. OVERVIEW
-----------
PubMed Central (PMC) is a free full-text archive of biomedical and life
sciences journal articles at the U.S. National Institutes of Health's
National Library of Medicine (NIH/NLM). The PMC Article Datasets include
full-text articles archived in PMC and made available under license terms
that allow for text mining and other types of secondary analysis and reuse.


2. HOW TO CITE
--------------
NIH NLM NCBI PubMed Central (PMC) Article Datasets - Full-Text Biomedical
and Life Sciences Journal Articles on AWS was accessed on DATE
from https://registry.opendata.aws/ncbi-pmc.


3. TERMS AND CONDITIONS
-----------------------
Accessing PMC data on the PMC Cloud Service indicates your acceptance of the
following Terms and Conditions. No charges, usage fees or royalties are paid
to NLM for these data.

PMC Specific Terms:

- Articles available from PMC are provided by the respective publishers 
  or authors. 
- Articles in PMC usually include an explicit copyright statement. See the
  PMC Copyright notice for more information:
  https://pmc.ncbi.nlm.nih.gov/about/copyright/.

General Terms and Conditions:

- Users of the data agree to:
  - acknowledge NLM as the source of the data in a clear and conspicuous
    manner,
  - NOT use the PubMed Central wordmark or the PMC logo in association or in
    connection with user's or any other party's product or service.
  - NOT adopt, use, or seek to register any mark or trade name confusingly
    similar to or suggestive of the PubMed Central wordmark or PMC logo
  - NOT to indicate or imply that NLM/NIH/HHS has endorsed its
    products/services/applications.
  
- Users who redistribute the data (services, products or raw data) agree to:
  - only distribute data that are licensed for redistribution,
  - maintain the most current version of all distributed data, or
  - make known in a clear and conspicuous manner that the
    products/services/applications do not reflect the most current/accurate
    data available from NLM.

- These data are produced with a reasonable standard of care, but NLM makes
  no warranties express or implied, including no warranty of merchantability
  or fitness for particular purpose, regarding the accuracy or completeness
  of the data. Users agree to hold NLM and the U.S. Government harmless from
  any liability resulting from errors in the data. NLM disclaims any
  liability for any consequences due to use, misuse, or interpretation of
  information contained or not contained in the data.

- NLM does not provide legal advice regarding copyright, fair use, or other
  aspects of intellectual property rights. See the NLM Copyright page:
  https://www.nlm.nih.gov/web_policies.html#copyright and the PMC Copyright
  notice: https://pmc.ncbi.nlm.nih.gov/about/copyright/

- NLM reserves the right to change the type and format of its machine-readable
  data. NLM will take reasonable steps to inform users of any changes to the
  format of the data before the data are distributed via the announcement
  section or subscription to email and RSS updates.

- The PubMed Central wordmark is a registered trademark of the U.S.
  Department of Health and Human Services (HHS). Unauthorized use of this
  mark is strictly prohibited.


4. STRUCTURE OF THE DATASET
---------------------------

An article in PMC may have more than one version associated with the same
Accession ID (PMCID), for example an author manuscript and a published
version. The dataset is organized by article version. It includes the
following components:

1. Objects for each of the roughly 8 million PMC article versions are
   collected under a prefix named by the PMC Accession ID and the article
   version number, for example `PMC13901.1`. The prefix includes:
    - an XML file for the article version, encoded according to the latest
      version of ANSI/NISO Z39.96-2015 JATS, and named corresponding to the
      parent prefix, for example `PMC13901.1.xml`,
    - a plain text version of the article, extracted from the XML and also
      named by article version, for example `PMC13901.1.txt`,
    - a JSON object listing core metadata (see below), named by the parent
      prefix, for example `PMC13901.1.json`, and,
    - when permissible by the publishers' licenses, additional media files,
      namely:
      - the PDF file of the article, and
      - images and supplementary data files. 

2. The JSON metadata objects are additionally collected under a `metadata`
   prefix. The JSON includes the following properties:
    - pmcid: the PubMed Central Accession ID
    - version: the article version number
    - pmid: the PubMed ID
    - doi: the Digital Object Identifier
    - title: the article title,
    - citation: the journal citation,
    - is_pmc_openaccess: whether the article version is part of the PMC
      Open Access Subset (https://pmc.ncbi.nlm.nih.gov/tools/openftlist/)
    - is_manuscript: whether the article version is an author manuscript
      (https://pmc.ncbi.nlm.nih.gov/about/authorms/),
    - is_historical_ocr: whether the article version is part of the
      historical back-scanning project
      (https://pmc.ncbi.nlm.nih.gov/about/scanning/)
    - is_retracted: whether the article version has been retracted,
    - license_code: a code for the license. This code
      - either corresponds to the Creative Commons license codes
        (https://creativecommons.org/share-your-work/cclicenses/),
      - or is set to 'TDM' for author manuscripts where the full text
        is available for text mining, and where the full text may
        also be used consistent with the principles of fair use under
        the copyright law.
    - xml_url: the S3 URL to the article XML. All S3 URLs in the JSON
      include the MD5 digest of the object in form of a URL parameter, md5.
    - pdf_url: the S3 URL to the article PDF, if available,
    - media_urls: a list of S3 URL to images and supplementary data
      files, if available,
    - text_url: the S3 URL to the plain text version.

3. An Amazon S3 inventory in CSV format is located at
   `s3://pmc-oa-opendata/inventory-reports/pmc-oa-opendata/metadata/`
   The inventory contains the following fields:
    - Bucket name - always `pmc-oa-opendata`
    - Key -  the object key for the JSON metadata object.
    - ETag - the entity tag or checksum of the JSON metadata object. The
      JSON contains the MD5 checksum of each object belonging to the article
      version. Therefore, a change to any of the objects will reflect in a
      changed ETag.
    - Last modified date - the object creation date or the last modified
      date of the JSON metadata file, whichever is the latest. The JSON
      contains the MD5 checksum of each object belonging to the article
      version. Therefore, a change to any of the objects will reflect in a
      changed Last modified date.

Here is a schematic overview of the bucket with only two article versions: 

  s3://pmc-oa-opendata/
  |-- PMC10009416.1
  |   |-- NPR2-43-85-g001.jpg
  |   |-- NPR2-43-85-s001.xlsx
  |   |-- PMC10009416.1.json
  |   |-- PMC10009416.1.pdf
  |   |-- PMC10009416.1.txt
  |   `-- PMC10009416.1.xml
  |-- PMC12788873.1
  |   |-- PMC12788873.1.json
  |   |-- PMC12788873.1.txt
  |   `-- PMC12788873.1.xml
  |-- metadata
  |   |-- PMC10009416.1.json
  |   `-- PMC12788873.1.json
  |-- inventory-reports/
  `-- README.txt


5. DATA ACCESS
-------------------------

The following demonstrates how to access the dataset using
the AWS command line interface. 

For anonymous access, add `--no-sign-request` to all `aws` commands.

5.1 ACCESSING ARTICLE DATA

1. To list the contents of the bucket:
  
    $ aws s3 ls s3://pmc-oa-opendata/

    Caution! This will print about 8 million prefixes. 
    To see a list of every article version, refer also 
    to the inventory in the next section.

2. To list the objects belonging to a specific article version: 

    $ aws s3 ls s3://pmc-oa-opendata/PMC10009402.1/
    
    Or via HTTPS with `curl` or in a browser:
    
    $ curl "https://pmc-oa-opendata.s3.amazonaws.com/?list-type=2&prefix=PMC10009402.1/"
    
       Note that an article-version name such as PMC10009402.1/ is an 
       S3 key prefix, not an object or directory. Opening that URL 
       directly returns NoSuchKey; use the ListObjectsV2 URL as shown
       above to list the objects under the prefix.

3. To download a specific object:

    $ aws s3 cp s3://pmc-oa-opendata/PMC10009402.1/PMC10009402.1.xml .
    
    Or:
    
    $ curl "https://pmc-oa-opendata.s3.amazonaws.com/PMC10009402.1/PMC10009402.1.xml"

4. To download all objects belonging to a specific article version: 

    $ aws s3 cp --recursive s3://pmc-oa-opendata/PMC10009402.1 PMC10009402.1

5. To see all versions belonging to a PMCID

    $ aws s3api list-objects-v2 --bucket pmc-oa-opendata --prefix "PMC11370360." \
    --delimiter "/" --query "CommonPrefixes[].Prefix" --output "text"
   
    Or:
   
    $ curl -s "https://pmc-oa-opendata.s3.amazonaws.com/?list-type=2&prefix=PMC11370360.&delimiter=/" | \
    grep -oP '(?<=<CommonPrefixes><Prefix>)[^<]+'

    outputs:
      PMC11370360.1
      PMC11370360.2


5.2 ACCESSING THE INVENTORY

The Amazon S3 inventory, in CSV format, is regenerated once a day.

1. To find the latest version

    $  aws s3 ls s3://pmc-oa-opendata/inventory-reports/pmc-oa-opendata/metadata/ \
       | awk '{print $2}' | grep -v hive | grep -v data | sort | tail -1  
    
    outputs, for example: 

        2026-01-18T01-00Z/

2. To read the manifest for a specific inventory version and retrieve the CSV path: 

    $ aws s3 cp s3://pmc-oa-opendata/inventory-reports/pmc-oa-opendata/metadata/2026-01-18T01-00Z/manifest.json - \
      | jq '.files[].key'
    
    outputs:

        "inventory-reports/pmc-oa-opendata/metadata/data/8f5c5e61-02eb-4ee2-b846-3fa7ae63dc17.csv.gz"

3. To then download and read the inventory: 

     $ aws s3 cp s3://pmc-oa-opendata/inventory-reports/pmc-oa-opendata/metadata/data/8f5c5e61-02eb-4ee2-b846-3fa7ae63dc17.csv.gz .
     $ gunzip 8f5c5e61-02eb-4ee2-b846-3fa7ae63dc17.csv.gz 
     $ head -3 8f5c5e61-02eb-4ee2-b846-3fa7ae63dc17.csv

     Outputs, for example:
        "pmc-oa-opendata","metadata/PMC10000002.1.json","2026-01-08T11:47:59.000Z","f25d9c5f5b85338f62156faeedfc1e95"
        "pmc-oa-opendata","metadata/PMC10000003.1.json","2026-01-08T11:55:14.000Z","a47959089c1fd488b91004eeb06adfa9"
        "pmc-oa-opendata","metadata/PMC10000005.1.json","2026-01-08T12:10:34.000Z","22ed20dfdd305479a4ade2d573514b3d"

Inventory reports are retained for 30 days and then automatically removed. 
If you need to archive a report long-term, download or copy it to another
location before it expires.


5.3 USING AN ESEARCH-S3 PIPELINE

The "ESearch" Entrez Programming Utility responds to a text query
with the list of matching PMC Identifiers, in integer form. Refer to
https://www.ncbi.nlm.nih.gov/books/NBK25497/ for API documentation.

Appending the filters "(open_access[Filter] OR author_manuscript[Filter])"
to the query will limit results to articles available in this dataset.

The articles can then be mapped to S3 prefixes and retrieved.

1. Run an eSearch, for example for alzheimers:

    $  curl -s "https://eutils.ncbi.nlm.nih.gov/eutils/esearch.fcgi?db=pmc&term=alzheimers+AND+(open_access[Filter]+OR+author_manuscript[Filter])&format=json" \
      | jq '.esearchresult.idlist'

    This returns an idlist:
      [
        "12810641",
        "12810747",
        ...
      ]

2. Find the articles version(s) associated with the PMCID, prefixing 'PMC' and adding the period:

    $ aws s3api list-objects-v2 --bucket pmc-oa-opendata --prefix "PMC12810641." \
    --delimiter "/" --query "CommonPrefixes[].Prefix" --output "text"

    returns:
       PMC12810641.1/

3. Download the respective article version:
    
    $ aws s3 cp --recursive s3://pmc-oa-opendata/PMC12810641.1/ PMC12810641.1/

For a complete list of PMC search fields, see
https://pmc.ncbi.nlm.nih.gov/about/userguide/. Here are a few example
queries:

- Find articles added on a specific day: 
  2026/01/18[pmcrdat] AND "(open_access[Filter] OR author_manuscript[Filter])" 

- Find articles added during a specific date range:
  2026/1/14:2026/1/31[pmcrdat] AND (open_access[Filter] OR author_manuscript[Filter])

- Find articles that permit commercial reuse:
  (
    cc0_license[Filter] OR cc_by_license[Filter] OR 
    cc_by-sa_license[Filter] OR cc_by-nd_license[Filter] 
   ) AND (open_access[Filter] OR author_manuscript[Filter]) 

- Find articles that only permit non-commercial reuse:
  (
    cc_by-nc_license[Filter] OR cc_by-nc-nd_license[Filter]
    OR cc_by-nc-sa_license[Filter]
   ) AND (open_access[Filter] OR author_manuscript[Filter])


6. VERSIONING AND UPDATE FREQUENCY
----------------------------------

Article versions are updated continuously. Updates include:
- addition of new article versions
- the update of one or all objects belonging to an existing article version
- in rare cases, the removal of an article version

The Amazon inventory is updated on a daily basis. This means the inventory
lags the bucket state and may not cover the most recent changes.


7. RELATED RESOURCES
--------------------

For additional information, please see:

- NIH NCBI PubMed Central (PMC) Article Datasets - Full-Text 
  Biomedical and Life Sciences Journal Articles on AWS:
  https://registry.opendata.aws/ncbi-pmc/
- PMC Open Access Subset: 
  https://pmc.ncbi.nlm.nih.gov/tools/openftlist/
- Accessing PMC Article Datasets Using Amazon Web Services
  https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/
- PMC User Guide: 
  https://pmc.ncbi.nlm.nih.gov/about/userguide/
- Entrez® Programming Utilities Help: 
  https://www.ncbi.nlm.nih.gov/books/NBK25501/


8. CONTACT AND SUPPORT
-----------------------

All questions should be directed to: pubmedcentral@ncbi.nlm.nih.gov 
```

## https://pmc.ncbi.nlm.nih.gov/tools/openftlist/
```text
 
 PMC Open Access Subset 
 The PMC Open Access Subset includes journal articles and preprints that are made available under Creative Commons or similar licenses that allow more liberal redistribution and reuse than a traditionally copyrighted work. The PMC Open Access Subset is one part of the PMC Article Datasets . 
 Not all articles in PMC are available for text mining and other reuse. 
 The PMC Cloud Service , PMC OAI-PMH Service , E-Utilities and BioC API are the only services that may be used for automated retrieval of PMC content. Systematic retrieval (or bulk retrieval) of articles through any other automated process is prohibited. 
 License terms vary. Please refer to the license statement in each article for specific terms of use. 
 Users of this dataset are directly and solely responsible for compliance with copyright restrictions and are expected to adhere to the terms and conditions defined by the copyright holder (see the PMC Copyright Notice ). 
 Search 
 Find all Open Access Subset articles in: 
 PMC with this search filter: open access[filter] 
 PubMed with this search filter: pubmed pmc open access[filter] 
 Learn about additional search filters that restrict results to certain license types . 
 Retrieval Methods 
 The PMC Open Access Subset articles and related metadata are available for retrieval via 
 Cloud Service , 
 PMC OAI-PMH Service , 
 E-Utilities and 
 BioC API Service . 
 Terms of Use 
 Within the PMC Open Access Subset articles are available for reuse, but license terms vary. Please refer to the license statement in easy article for specific terms of use. 
 How to Cite 
 NIH NLM NCBI PubMed Central (PMC) Article Datasets - Full-Text Biomedical and Life Sciences Journal Articles on AWS was access on DATE from https://registry.opendata.aws/ncbi-pmc. 
 Last modified: Mon Aug. 24 2026
 ```

## https://pmc.ncbi.nlm.nih.gov/about/copyright/
```text
 
 PMC Copyright Notice 
 Articles available from PubMed Central (PMC) are provided by the respective publishers or authors. Articles in PMC usually include an explicit copyright statement. To see the details for any given record, see the “Copyright and License information” link on an article record. In the absence of a copyright statement, users should assume that standard copyright protection applies, unless the article contains an explicit statement to the contrary. In case of doubt, contact the journal publisher to verify the copyright status of an article. 
 Users of PMC are directly and solely responsible for compliance with copyright restrictions and are expected to adhere to the terms and conditions defined by the copyright holder. Transmission, reproduction, or reuse of protected material, beyond the license terms or those allowed by the fair use principles of the copyright laws, requires the written permission of the copyright owners. U.S. fair use information is available from the U.S. Copyright Office. 
 Restrictions on the Systematic Downloading of Articles 
 Systematic downloading of batches of articles from the main PMC web site, in any way, is prohibited because of copyright restrictions. 
 PMC makes certain subsets of articles (i.e., the PMC Article Datasets ) accessible through auxiliary services that may be used for automated retrieval and downloading. These are: 
 the PMC OAI-PMH service ; 
 the PMC FTP service ; and 
 the PMC Cloud Service . 
 These services are the only services that may be used for this purpose. Do not use any other automated processes for downloading articles, even if you are only retrieving articles from the PMC Article Datasets (including the PMC Open Access Subset ). 
 Open Access Articles 
 Articles that are "open access" in PMC are made available under a Creative Commons or similar license that allows more liberal redistribution and reuse than a traditional copyrighted work. Many articles in PMC are protected by U.S. and/or foreign copyright laws, even though PMC provides free access to it. Some journals use the label "open access" for an article that is available free at time of publication, but is still subject to traditional copyright restrictions. 
 Open access articles are included in the PMC Open Access Subset and can be found in PMC by searching open access[filter] . This subset also includes a number of U.S. government publications, e.g., 
 Addiction Science & Clinical Practice (vol. 1 through vol. 6) 
 Alcohol Research: Current Reviews 
 Emerging Infectious Diseases 
 Environmental Health Perspectives 
 Journal of Research of NIST 
 Morbidity and Mortality Weekly Report 
 Preventing Chronic Disease 
 Articles published in these journals are in the public domain and may be used and reproduced without special permission. However, anyone using the material is requested to properly cite and acknowledge the source. 
 Please note open access and public domain articles may still contain photographs or illustrations copyrighted by other commercial organizations or individuals that may not be used without obtaining prior approval from the holder of the copyright. 
 Author Manuscripts 
 Author manuscripts added to PMC in compliance with a funder policy often do not include copyright statements or license terms. Authors own the original copyrights to materials they write. Consistent with individual arrangements with authors' employing institutions, authors often transfer some or all of these rights to the publisher when the journal agrees to publish their paper. Some publishers may ask authors to transfer these rights when the paper is first submitted to the journal. Journal-level policy details may be available from the publisher’s website. 
 PMC provides long-term preservation of author manuscripts and makes them available free to read, text mine , and for other uses consistent with the principles of Fair Use. 
 Digitized Articles 
 Articles added to PMC as part of a digitization project often do not include copyright statements. Users should assume that standard copyright protection applies, unless the article contains an explicit statement to the contrary. 
 Some of the digitized articles are distributed under a Creative Commons license and note that in the article record. Those that are covered by a Creative Commons license are included in the PMC Open Access Subset . 
 Digitized articles that are in the public domain carry a statement indicating that they are free from known copyright as described by the Creative Commons Public Domain Mark 1.0 . These articles are also included in the PMC Open Access Subset . 
 Last modified: Tue Sept. 9 2025
 ```

## https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/
```text
 
 Accessing PMC Article Datasets Using Amazon Web Services 
 As part of our Cloud Service , PMC makes the datasets described below freely accessible on Amazon Web Services (AWS), without charge, through either an HTTPS or S3 URL, and without any log-in requirement for retrieval. The National Library of Medicine works with the AWS Open Data Sponsorship Program to provide this access. Read on to learn why and how you may access these datasets from our AWS Cloud Service. 
 August 26, 2026: PMC's Article Dataset Distribution Service Changes Are Complete 
 Changes to PMC's Article Dataset Distribution Service, first announced in February , are now complete. All legacy PMC Article Dataset files on the FTP and Cloud Services were removed the week of August 24, 2026. 
 For complete details about this transition, please see the NCBI Insights blog post and our documentation on Accessing PMC Article Datasets Using Amazon Web Services 
 Description and Location of PMC Article Datasets on AWS 
 Resource type 
 S3 Bucket, world-readable 
 Amazon Resource Name (ARN) 
 arn:aws:s3:::pmc-oa-opendata 
 AWS Regions 
 us-east-1 
 AWS Regions 
 us-east-1 
 Add --no-sign-request to any AWS CLI command to access the bucket anonymously. 
 The README.txt file in the S3 bucket is kept up to date with technical information such as: 
 Structure of the Datasets 
 Inventory 
 Versioning and Update Frequency 
 S3 Bucket Schematic Overview 
 AWS CLI Data Access 
 Using an eSearch-S3 Pipeline 
 FAQs 
 Q: How does versioning work and which version should I use? 
 A: Most articles in the PMC Article Datasets have only one version, version 1. When multiple versions do exist, it is for one of two reasons: 
 The journal or preprint server uses versions. If the journal or preprint server versions their articles, PMC maintains those versions. 
 PMC holds both an author manuscript and a final published version. You can identify author manuscripts using the is_manuscript property in the article's JSON metadata ojbect (set to "yes"). See Author Manuscripts in PMC for more information. 
 The version number reflects the sequence in which PMC processed the deposited versions. 
 PMC does not create a new version when changes are made to an article's content or metadata. When an article is updated, the LastModifiedDate in the inventory and the MD5 values in the JSON metadata object will reflect the update, but no new version prefix is created. See About the Content in PMC for an overview of the types of content in PMC. 
 A higher version number does not mean the version is more recent or should be preferred over a lower-numbered version, except for case 1 above. Version numbers are assigned sequentially as PMC processes file sets, but the version number alone does not indicate whether a version is the author manuscript or is the final published version. It does not indicate which version is preferred for a given use case. To determine what a given version is, inspect its JSON metadata object, which indicates whether it is an author manuscript (is_manuscript). The inventory documentation in the README.txt file describes the fields available in the JSON metadata objects. 
 If a version is removed from the S3 bucket, its prefix and all associated files are deleted from the bucket with no explicit notification. Inventory reconciliation is the only supported way to detect removals. See Accessing the Inventory in the README.txt file for details on working with inventory snapshots. 
 Q: Why is there a version 2 but no version 1 in the dataset? 
 A: In some cases you may find that a prefix such as PMC12805672.2 exists in the bucket while PMC12805672.1 does not. This commonly occurs when version 1 does not have an appropriate license and therefore is not part of the PMC Article Datasets. Do not assume that a version 1 always exists for every PMCID in the S3 bucket. 
 Q: How current is the inventory? Will articles added or updated today appear in it? 
 A: The S3 Inventory is generated once per day. The inventory always lags the current state of the bucket — articles added, updated, or removed since the most recent snapshot was generated will not be reflected in it. See Accessing the Inventory in the README.txt file for more information on the inventory structure and how to access the latest snapshot. 
 Q: What does LastModifiedDate in the inventory CSV represent? 
 A: LastModifiedDate is the object creation date or the last modified date of the JSON metadata object (documented in the README.txt file) for that article version, whichever is the latest. It reflects the last time the JSON metadata object for that version was written to the S3 bucket, which can happen for reasons unrelated to content changes (e.g., metadata enrichment, reprocessing runs, or schema updates). 
 Q: Can the same PMCID appear in both the "open access"[filter] and "author manuscript"[filter] search filters? 
 A: Yes. The most common reason is that an author manuscript has a Creative Commons license — in that case, it qualifies as open access and will be returned by both search filters even if there is only one version of the article in the dataset. A PMCID may also appear in both search filters if it has multiple versions, one of which is an open access published article and another of which is an author manuscript. When building workflows that depend on specific version types, use the JSON metadata for each version to determine its type and license rather than relying solely on search filter results. See the PMC User Guide for documentation on available search filters. 
 Q: The legacy Cloud Service AND FTP Service separated articles into oa_comm and oa_noncomm directories. How do I retrieve only articles that allow commercial reuse? 
 A: The updated PMC Cloud Service does not separate articles by license category at the directory level, however, there are several different approaches you can use to identify articles by license category. Here are a few suggestions: 
 First method: License information is available per article version in the JSON metadata object. You can read each article's JSON metadata to check its license and retrieve only the versions whose licenses meet your requirements. JSON metadata fields are described in the inventory documentation in the README.txt file. This method might benefit from using some of the advanced tools available for working with AWS inventory and bucket files. 
 Second method: PMC search filters for license types allow you to find articles by a specific Creative Commons license type or set of types. These searches are available in the NCBI eUtilities that can be used in automated scripting. 
 To find articles available for commercial reuse that have files available for retrieval from our Cloud Service, use a variation of the following query: 
 ((cc0 license[filter] OR cc by license[filter] OR cc by-sa license[filter] OR cc by-nd license[filter]) OR author manuscript[sb]) NOT pmc embargo[filter] 
 This returns articles with a commercial Creative Commons license, plus all distributed author manuscripts (which are available for commercial reuse regardless of license) and excludes currently embargoed articles. These results can then be combined into an eSearch-S3 pipeline (documented in the README.txt file) to retrieve the corresponding files. See the PMC User Guide section on searching by license for a full list of available license filters. 
 Third method: The PMC OAI-PMH API output includes a machine-readable license in the <dc:rights> element in the compact metadata record when you use the metadataPrefix=oai_dc format. You could retrieve all records in the set=pmc-open and then parse the records to find the PMCIDs with the license values you want. 
 Q: The legacy Cloud Service had separate locations for author manuscripts and the Historical OCR Dataset. How do I identify articles of these types in the updated structure? 
 A: In the updated PMC Cloud Service, all article versions are stored together in a single bucket regardless of type. The JSON metadata object for each article version contains the information needed to identify its type, including whether it is an author manuscript or part of the Historical OCR Dataset . A full description of JSON metadata fields is available in the inventory documentation in the README.txt file. 
 Q: The ESearch API only returns the first 10,000 results. How do I retrieve more than 10,000 records? 
 A: ESearch is capped at 10,000 returned records per query. To work around this: 
 Use EDirect (esearch + efetch in the NCBI EDirect toolkit ), which handles pagination automatically and can retrieve more than 10,000 records. 
 Subdivide your query using date filters (e.g., pmcrdat), license filters ("cc by license"[filter], etc.), or other fields documented in the PMC User Guide to keep each sub-query under 10,000 results and then combine the results. 
 Use the daily inventory CSV (documented in the README.txt file as your source of PMCIDs rather than ESearch — the inventory is a complete snapshot and has no record limit. 
 Q: Is there a way to get all the article PDFs easily? 
 A: You can search for all articles with PDFs that are part of the PMC Open Access Subset, and build that search into a pipeline (such as the eUtilities eSearch-S3 pipeline (documented in the README.txt file) limited to PDF file retrieval) to retrieve all the PDFs. 
 Find all articles added August 17, 2026 with PDFs that are available as part of the PMC Article Datasets 
 open_access[filter] AND has_pdf[filter] NOT pmc embargo[filter] AND 2026/08/17[pmcrdat] 
 Q. Where do I find the baseline and incremental files? 
 A. There are no longer baseline bulk file packages that contain the XML or TXT for millions of articles. 
 As there are no baseline files, there are also no incremental files. Instead, each individual file will have a timestamp and ETag that will be updated if the file changes. The bucket inventory (see documentation in the README.txt file) includes S3 modification dates as well as ETag data. 
 If you want to retrieve all the articles that have been added on a specific date or in a specific date range, you can use these queries with eSearch combined into an eSearch-S3 pipeline (documented in the README.txt file). 
 Find articles added on a specific day 
 2026/08/19[pmcrdat] AND (open_access[filter] OR author_manuscript[filter]) 
 This search query will find all articles added on 2026/08/19 that are available for automated retrieval. 
 Find articles added during a specific date range 
 2026/08/13:2026/08/15[pmcrdat] AND (open_access[filter] OR author_manuscript[filter]) 
 This search query will find all articles added from 2026/08/13 through 2026/08/15 that are available for automated retrieval. 
 Q. Do I need an account to retrieve the files from the AWS Cloud? 
 A. No account is necessary to retrieve files from the AWS Cloud to your local storage. You will need to add –no-sign-request to all of your command line statements while using the AWS CLI in order to do this. Access is also available without login using a URL in a browser or in a Curl command. The URLs all start with https://pmc-oa-opendata.s3.amazonaws.com/. 
 Engage 
 NCBI wants your feedback on accessing PMC Article Datasets using AWS. Write to the PMC Help Desk . 
 Last modified: Mon Aug. 31 2026
 ```

## https://pmc.ncbi.nlm.nih.gov/tools/ftp/
```text
 
 FTP Service 
 August 26, 2026: PMC's Article Dataset Distribution Service Changes Are Complete 
 Changes to PMC's Article Dataset Distribution Service, first announced in February , are now complete. All legacy PMC Article Dataset files on the FTP and Cloud Services were removed the week of August 24, 2026. 
 For complete details about this transition, please see the NCBI Insights blog post and our documentation on Accessing PMC Article Datasets Using Amazon Web Services 
 The PMC File Transfer Protocol (FTP) Service supports PMC with the following service: 
 PMC ID Cross-referencing 
 Cross reference any PMC article ID with identifiers such as PubMed IDs, DOIs, and Author Manuscript IDs 
 File: PMC-ids.csv.gz, a file in the top-level FTP directory 
 Base FTP URL: https://ftp.ncbi.nlm.nih.gov/pub/pmc 
 NCBI supports secure FTP via SFTP. Please use SFTP or the HTTPS protocol, e.g. https://ftp.ncbi.nlm.nih.gov/pub/pmc/PMC-ids.csv.gz 
 Last modified: Thu Aug. 20 2026
 ```

## https://pmc.ncbi.nlm.nih.gov/tools/oa-service/
```text
 
 OA Web Service API 
 August 25, 2026 
 As part of the PMC Article Dataset Changes announced on February 12, 2026 , the PMC OA Web Service is no longer available. Please see the PMC Article Datasets page for more information. 
 Last modified: Wed Aug. 19 2026
 ```
