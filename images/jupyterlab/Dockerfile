#
# NOTE: Use the docker-bake.hcl file to build this image correctly.
#
ARG BASE_IMAGE=sas_kernel
FROM $BASE_IMAGE

USER root
RUN echo "hi"

# Install AMD AOCL
ARG AOCL_VERSION=4.0
ENV AOCL_PATH=/opt/amd/aocl/${AOCL_VERSION}
ARG AOCL_SHA256=8a249e727beb8005639b4887074e1ea75020267ed1ac25520876a7ad21d0f4f6
RUN cd ${RESOURCES_PATH} && \
    wget --quiet https://download.amd.com/developer/eula/aocl/aocl-4-0/aocl-linux-aocc-${AOCL_VERSION}.tar.gz -O /tmp/aocl-linux-aocc-${AOCL_VERSION}.tar && \
    echo "${AOCL_SHA256} /tmp/aocl-linux-aocc-${AOCL_VERSION}.tar" | sha256sum -c - && \
    tar xf /tmp/aocl-linux-aocc-${AOCL_VERSION}.tar -C ./ && \
    cd ./aocl-linux-aocc-${AOCL_VERSION} && \
    /bin/bash ./install.sh -t /opt/amd/aocl && \
    cp setenv_aocl.sh ${AOCL_PATH} &&\
    rm /tmp/aocl-linux-aocc-${AOCL_VERSION}.tar

# Install AMD AOCC
ARG AOCC_VERSION=4.0.0
ARG AOCC_SHA256=2729ec524cbc927618e479994330eeb72df5947e90cfcc49434009eee29bf7d4
RUN cd ${RESOURCES_PATH} && \
   wget --quiet https://download.amd.com/developer/eula/aocc-compiler/aocc-compiler-${AOCC_VERSION}.tar -O /tmp/aocc-compiler-${AOCC_VERSION}.tar && \
   echo "${AOCC_SHA256} /tmp/aocc-compiler-${AOCC_VERSION}.tar" | sha256sum -c - && \
   tar xf /tmp/aocc-compiler-${AOCC_VERSION}.tar -C ./ && \
   cd ./aocc-compiler-${AOCC_VERSION} && \
   /bin/bash ./install.sh && \
   rm /tmp/aocc-compiler-${AOCC_VERSION}.tar

# Setup the fabrik setup for the image.
# Copy all the requirement file.  
COPY runtime2.0.yaml /tmp/runtime2.0.yaml
# COPY runtime2.0.yaml /meow # this doesnt copy the file in the folder, but creates a file from the content of the original one. 
COPY runtime2.0.yaml clean_runtimes.py excludes.yml test_clean_runtimes.py /meow/

USER root
RUN fix-permissions /meow/

RUN conda env create \
    -f /tmp/runtime2.0.yaml \
    -n conda-fabric-env

COPY meow.sh /opt/conda/envs/condaenv/etc/conda/activate.d/meow.sh
COPY woog.sh /opt/conda/envs/condaenv/etc/conda/deactivate.d/woog.sh

#
# Acticaet the env
# Run the cleanup script
# Deactivate the env
## Or auto run the python when 


# Remove the joblib
RUN rm /opt/conda/envs/conda-fabric-env/conda-meta/joblib-1.6.0-pyhcf101f3_0.json
# RUN conda activate conda-fabric-env/
#     ipython kernel install --name conda-fabric-env --user 

RUN curl -fsSL "https://repo1.maven.org/maven2/io/delta/delta-spark_4.1_2.13/4.2.0/delta-spark_4.1_2.13-4.2.0.jar" -o /tmp/delta-spark_4.1_2.13-4.2.0.jar \
    && curl -fsSL "https://repo1.maven.org/maven2/io/delta/delta-storage/4.2.0/delta-storage-4.2.0.jar" -o /tmp/delta-storage-4.2.0.jar

USER $NB_USER
   